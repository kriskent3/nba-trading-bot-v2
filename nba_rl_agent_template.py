"""
nba_rl_agent_template.py  (v3 - RTX 2060 / CUDA Ready + Overfitting Protections)
==================================================================================
Full Deep Q-Network (DQN) Implementation using PyTorch.
Architecture: Input(6) -> FC(64) -> Dropout(0.2) -> ReLU -> FC(64) -> Dropout(0.2) -> ReLU -> Output(3)

Actions:
    0 = No Bet (Pass)
    1 = Bet YES (Buy)
    2 = Bet NO  (Sell/Fade)

State Vector (6-dimensional):
    [Historical Win Rate, Era ID (encoded), Is Home (0/1), Market Price,
     Back-to-Back Penalty, Three-Point Attempt Rate]

Overfitting Protections Applied:
    - Dropout(p=0.2) after each hidden ReLU layer
    - Adam optimizer with L2 weight decay (weight_decay=1e-4)
    - STATE_SIZE expanded from 4 -> 6 with physically meaningful features

CUDA:
    Automatically uses RTX 2060 (or any CUDA GPU) if available.
    Falls back to CPU gracefully.
"""

import random
import numpy as np
from collections import deque

import torch
import torch.nn as nn
import torch.optim as optim
import torch.nn.functional as F

# ─────────────────────────────────────────────────────────
# DEVICE SELECTION  (RTX 2060 / CUDA)
# ─────────────────────────────────────────────────────────
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

# ─────────────────────────────────────────────────────────
# HYPERPARAMETERS
# ─────────────────────────────────────────────────────────
STATE_SIZE        = 6            # Expanded: +b2b_penalty, +3par
ACTION_SIZE       = 3            # 0=No Bet, 1=Bet YES, 2=Bet NO
HIDDEN_SIZE       = 64
LEARNING_RATE     = 0.001
WEIGHT_DECAY      = 1e-4         # L2 regularization to prevent overfitting
GAMMA             = 0.95         # Discount rate for future rewards
EPSILON_START     = 1.0          # Full exploration at the start
EPSILON_MIN       = 0.05         # Never go fully greedy
EPSILON_DECAY     = 0.9997       # Slower per-step decay across large datasets
BATCH_SIZE        = 64
REPLAY_BUFFER_CAP = 10_000
TARGET_UPDATE_FREQ = 50          # Sync target net every N steps
DROPOUT_RATE      = 0.2          # Dropout probability after each hidden layer

# Reward shaping constants
REWARD_WIN        =  1.0         # Profit on a correct bet
REWARD_LOSS       = -1.0         # Penalty for losing capital
REWARD_NO_BET     = -0.005       # Tiny penalty to incentivise finding edges
REWARD_NEG_EV     = -0.5         # Heavy penalty for taking -EV bets

# EV threshold — bets taken below this are flagged as negative EV
MIN_EV_THRESHOLD  = 0.01         # Lowered: lets agent discover near-edge bets

# Era encoding map (matches nba_scout_analysis.py)
ERA_MAPPING = {
    "HEAT_BIG3_ERA"    : 1,
    "HEAT_REBUILD_ERA" : 2,
    "HEAT_BUTLER_ERA"  : 3,
    "LAKERS_KOBE_FINAL": 4,
    "LAKERS_YOUNG_CORE": 5,
    "LAKERS_LEBRON_ERA": 6,
    "NUGGETS_JOKIC"    : 7,
    "CELTICS_TATUM"    : 8,
    "GENERIC_ERA"      : 0,
}


# ─────────────────────────────────────────────────────────
# 1. NEURAL NETWORK (Q-Function Approximator)
# ─────────────────────────────────────────────────────────
class QNetwork(nn.Module):
    """
    Two-hidden-layer fully connected network with Dropout regularization.
    Maps 6-dimensional state -> Q-values for each of the 3 actions.

    Dropout(0.2) after each ReLU prevents co-adaptation of neurons
    and reduces overfitting on the historical NBA training data.
    """
    def __init__(self, state_size: int = STATE_SIZE, action_size: int = ACTION_SIZE):
        super(QNetwork, self).__init__()
        self.fc1     = nn.Linear(state_size, HIDDEN_SIZE)
        self.drop1   = nn.Dropout(p=DROPOUT_RATE)
        self.fc2     = nn.Linear(HIDDEN_SIZE, HIDDEN_SIZE)
        self.drop2   = nn.Dropout(p=DROPOUT_RATE)
        self.out     = nn.Linear(HIDDEN_SIZE, action_size)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.drop1(F.relu(self.fc1(x)))
        x = self.drop2(F.relu(self.fc2(x)))
        return self.out(x)


# ─────────────────────────────────────────────────────────
# 2. REPLAY BUFFER
# ─────────────────────────────────────────────────────────
class ReplayBuffer:
    """
    Fixed-size circular buffer storing (state, action, reward, next_state, done) tuples.
    Provides random mini-batch sampling to break temporal correlations.
    All tensors are moved to DEVICE for GPU-accelerated learning.
    """
    def __init__(self, capacity: int = REPLAY_BUFFER_CAP):
        self.buffer = deque(maxlen=capacity)

    def push(self, state, action, reward, next_state, done):
        self.buffer.append((state, action, reward, next_state, done))

    def sample(self, batch_size: int):
        batch = random.sample(self.buffer, batch_size)
        states, actions, rewards, next_states, dones = zip(*batch)
        return (
            torch.tensor(np.array(states),      dtype=torch.float32).to(DEVICE),
            torch.tensor(actions,               dtype=torch.long).to(DEVICE),
            torch.tensor(rewards,               dtype=torch.float32).to(DEVICE),
            torch.tensor(np.array(next_states), dtype=torch.float32).to(DEVICE),
            torch.tensor(dones,                 dtype=torch.float32).to(DEVICE),
        )

    def __len__(self):
        return len(self.buffer)


# ─────────────────────────────────────────────────────────
# 3. DQN AGENT
# ─────────────────────────────────────────────────────────
class NBABettingAgent:
    """
    Deep Q-Network agent with:
     - Online Q-Network  (trained every step)
     - Target Q-Network  (synced periodically for training stability)
     - Epsilon-Greedy policy (explore during training, exploit at inference)
     - Reward shaping that penalises negative EV bets heavily
     - CUDA / GPU acceleration via DEVICE
     - Dropout + L2 weight decay for overfitting protection
    """

    def __init__(self, state_size: int = STATE_SIZE, action_size: int = ACTION_SIZE):
        self.state_size  = state_size
        self.action_size = action_size
        self.epsilon     = EPSILON_START
        self.step_count  = 0
        self.device      = DEVICE

        # Online & Target networks — moved to GPU
        self.q_network      = QNetwork(state_size, action_size).to(self.device)
        self.target_network = QNetwork(state_size, action_size).to(self.device)
        self.target_network.load_state_dict(self.q_network.state_dict())
        self.target_network.eval()

        # Adam with L2 weight decay (prevents overfitting)
        self.optimizer = optim.Adam(
            self.q_network.parameters(),
            lr=LEARNING_RATE,
            weight_decay=WEIGHT_DECAY,
        )
        self.memory = ReplayBuffer()

    # ----------------------------------------------------------
    # STATE BUILDER  (6-dimensional)
    # ----------------------------------------------------------
    def get_state(self,
                  historical_win_rate: float,
                  era_id: str,
                  is_home: bool,
                  kalshi_price: float,
                  b2b_penalty: float = 0.0,
                  three_point_attempt_rate: float = 0.0) -> np.ndarray:
        """
        Translates raw game data into the 6-dimensional state vector.

        Args:
            historical_win_rate      : Season win-rate probability (0-1)
            era_id                   : String era label (e.g. 'LAKERS_LEBRON_ERA')
            is_home                  : True if the team plays at home
            kalshi_price             : Market-implied probability (0-1)
            b2b_penalty              : Back-to-back fatigue flag (0.0 or 1.0)
            three_point_attempt_rate : 3PA rate as fraction of total FGA (0-1)

        Returns:
            np.ndarray of shape (6,)
        """
        era_value = ERA_MAPPING.get(era_id, 0) / max(ERA_MAPPING.values())  # normalised 0->1
        return np.array([
            float(historical_win_rate),
            float(era_value),
            float(int(is_home)),
            float(kalshi_price),
            float(np.clip(b2b_penalty, 0.0, 1.0)),
            float(np.clip(three_point_attempt_rate, 0.0, 1.0)),
        ], dtype=np.float32)

    # ----------------------------------------------------------
    # EPSILON-GREEDY POLICY
    # ----------------------------------------------------------
    def decide_action(self, state: np.ndarray, training: bool = True) -> int:
        """
        Epsilon-Greedy action selection.

        During training  : explores randomly with prob e, exploits with prob 1-e.
        During inference : always exploits (greedy).

        Returns:
            action (int): 0=No Bet, 1=Bet YES, 2=Bet NO
        """
        if training and random.random() < self.epsilon:
            return random.randrange(self.action_size)

        state_tensor = torch.tensor(state, dtype=torch.float32).unsqueeze(0).to(self.device)
        # Put network in eval mode for inference (disables dropout)
        self.q_network.eval()
        with torch.no_grad():
            q_values = self.q_network(state_tensor)
        # Return to train mode
        self.q_network.train()
        return int(q_values.argmax(dim=1).item())

    # ----------------------------------------------------------
    # REWARD FUNCTION
    # ----------------------------------------------------------
    def calculate_reward(self,
                         action: int,
                         game_outcome: str,   # 'W' or 'L'
                         model_prob: float,
                         market_price: float,
                         cost: float = 0.01) -> float:
        """
        Shapes the reward signal to:
         + Profit on a correct directional bet
         - Penalise lost capital
         - Mildly penalise No Bet (to push agent to find edges)
         - Heavily penalise taking mathematically -EV bets

        EV = model_prob * (1/market_price - 1) - (1 - model_prob)
        """
        # No-bet action -- small negative to encourage edge-finding
        if action == 0:
            return REWARD_NO_BET

        # Calculate EV for the chosen side
        if action == 1:  # Betting YES (home/favoured team)
            ev  = model_prob * (1.0 / market_price - 1.0) - (1.0 - model_prob)
            won = (game_outcome == 'W')
        else:            # Betting NO (away/underdog team)
            fade_prob  = 1.0 - model_prob
            fade_price = 1.0 - market_price
            ev  = fade_prob * (1.0 / (fade_price + 1e-9) - 1.0) - (1.0 - fade_prob)
            won = (game_outcome == 'L')

        # Penalise -EV bets heavily, regardless of outcome
        if ev < MIN_EV_THRESHOLD:
            return REWARD_NEG_EV

        # Outcome reward net of cost
        if won:
            return REWARD_WIN - cost
        else:
            return REWARD_LOSS - cost

    # ----------------------------------------------------------
    # EXPERIENCE STORAGE
    # ----------------------------------------------------------
    def remember(self, state, action, reward, next_state, done: bool):
        self.memory.push(state, action, reward, next_state, done)

    # ----------------------------------------------------------
    # BACKPROPAGATION / LEARNING STEP
    # ----------------------------------------------------------
    def learn(self) -> float | None:
        """
        Samples a mini-batch from the replay buffer and performs
        one gradient descent step using the Bellman equation:

            Q_target = r + gamma * max_a' Q_target(s', a')   (if not done)

        Returns:
            loss value (float) or None if buffer not yet large enough
        """
        if len(self.memory) < BATCH_SIZE:
            return None

        states, actions, rewards, next_states, dones = self.memory.sample(BATCH_SIZE)

        # Ensure network is in training mode (enables dropout)
        self.q_network.train()

        # Current Q-values for the taken actions
        q_values  = self.q_network(states)
        q_current = q_values.gather(1, actions.unsqueeze(1)).squeeze(1)

        # Target Q-values (bootstrapped from target network — eval mode, no dropout)
        self.target_network.eval()
        with torch.no_grad():
            q_next   = self.target_network(next_states).max(1)[0]
            q_target = rewards + GAMMA * q_next * (1.0 - dones)

        # Huber loss (robust to outlier rewards)
        loss = F.smooth_l1_loss(q_current, q_target)

        self.optimizer.zero_grad()
        loss.backward()
        # Gradient clipping prevents exploding gradients
        nn.utils.clip_grad_norm_(self.q_network.parameters(), max_norm=1.0)
        self.optimizer.step()

        # Decay exploration rate
        self.epsilon = max(EPSILON_MIN, self.epsilon * EPSILON_DECAY)

        # Sync target network periodically
        self.step_count += 1
        if self.step_count % TARGET_UPDATE_FREQ == 0:
            self.target_network.load_state_dict(self.q_network.state_dict())

        return loss.item()

    # ----------------------------------------------------------
    # MODEL PERSISTENCE
    # ----------------------------------------------------------
    def save(self, path: str = "dqn_nba_agent.pth"):
        torch.save({
            "q_network"     : self.q_network.state_dict(),
            "target_network": self.target_network.state_dict(),
            "epsilon"       : self.epsilon,
            "step_count"    : self.step_count,
        }, path)
        print(f"[DQN] Model saved -> {path}")

    def load(self, path: str = "dqn_nba_agent.pth"):
        checkpoint = torch.load(path, map_location=self.device)
        self.q_network.load_state_dict(checkpoint["q_network"])
        self.target_network.load_state_dict(checkpoint["target_network"])
        self.epsilon    = checkpoint["epsilon"]
        self.step_count = checkpoint["step_count"]
        print(f"[DQN] Model loaded <- {path} | eps={self.epsilon:.4f}")


print(f"DQN Agent v3 initialised (PyTorch). Device: {DEVICE}. STATE_SIZE={STATE_SIZE}.")
