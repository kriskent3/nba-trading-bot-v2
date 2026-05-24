from build123d import *
try:
    print("Testing Cone...")
    c = Cone(radius=1, height=1)
    print("Cone works")
except Exception as e:
    print(f"Cone failed: {e}")

try:
    print("\nTesting Loft...")
    c1 = Circle(radius=1)
    c2 = Circle(radius=2)
    l = Loft([(c1, (0,0,0)), (c2, (0,0,1))])
    print("Loft works")
except Exception as e:
    print(f"Loft failed: {e}")
