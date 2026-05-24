from build123d import *
import math

def test_step_export():
    try:
        # Create a simple box
        box = Box(10, 10, 10)
        output_path = "test_box.step"
        
        # Try direct method
        try:
            print("Attempting box.export_step()...")
            box.export_step(output_path)
            print("box.export_step() succeeded.")
        except Exception as e:
            print(f"box.export_step() failed: {e}")
            
            # Try module-level export_step
            print("Attempting module-level export_step()...")
            from build123d import export_step
            export_step(box, output_path)
            print("module-level export_step() succeeded.")
            
        import os
        if os.path.exists(output_path):
            print(f"SUCCESS: {output_path} created.")
        else:
            print(f"FAILURE: {output_path} not found.")
            
    except Exception as e:
        print(f"Test failed with error: {e}")

if __name__ == "__main__":
    test_step_export()
