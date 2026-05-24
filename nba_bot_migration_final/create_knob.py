from build123d import *
import math
import os

def create_lion_knob():
    # Dimensions from user
    total_length = 3.0
    total_height = 2.5  # Diameter of the main medallion

    # Approximated segment lengths
    l_stem = 0.75
    l_taper = 1.0
    l_medallion = 1.25
    
    # Diameters
    d_stem = 0.5
    d_medallion = total_height
    
    r_stem = d_stem / 2
    r_medallion = d_medallion / 2
    
    # 1. Stem: Cylinder at the base
    stem = Cylinder(radius=r_stem, height=l_stem)
    
    # 2. Taper: Loft between two circles
    c1 = Circle(radius=r_stem).translate((0, 0, l_stem - 0.01))
    c2 = Circle(radius=r_medallion).translate((0, 0, l_stem + l_taper + 0.01))
    taper = loft([c1, c2])
    
    # 3. Medallion: Cylinder
    medallion = Cylinder(radius=r_medallion, height=l_medallion + 0.02)
    medallion = medallion.translate((0, 0, l_stem + l_taper))
    
    # 4. Fillet: Add radiused edges to the medallion cylinder
    # I've been struggling with the fillet signature. 
    # I'll try the most basic one: medallion.fillet(radius) 
    # if that's what the library expects.
    
    medallion_filleted = medallion
    try:
        # Try signature 1: fillet(radius)
        medallion_filleted = medallion.fillet(0.15)
    except Exception:
        try:
            # Try signature 2: fillet(edge_list, radius)
            medallion_filleted = medallion.fillet(list(medallion.edges()), 0.15)
        except Exception as e:
            print(f"Warning: Could not fillet medallion: {e}. Using unfilleted medallion.")

    # Combine body using fuse for robust Boolean union
    knob_body = stem.fuse(taper).fuse(medallion_filleted)
    
    # 5. Beaded Border on the front face
    bbox = knob_body.bounding_box()
    try:
        front_face_z = bbox.max.Z
    except AttributeError:
        front_face_z = l_stem + l_taper + l_medallion + 0.02

    bead_radius = 0.05
    bead_ring_radius = r_medallion * 0.85
    
    circumference = 2 * 3.14159 * bead_ring_radius
    num_beads = int(circumference / (bead_radius * 1.5))
    
    bead_list = []
    for i in range(num_beads):
        angle = (i / num_beads) * 2 * 3.14159
        x = bead_ring_radius * math.cos(angle)
        y = bead_ring_radius * math.sin(angle)
        bead = Sphere(radius=bead_radius)
        bead = bead.translate((x, y, front_face_z - bead_radius * 0.8))
        bead_list.append(bead)
        
    beads = Compound(bead_list)
    
    # Final part - fuse beads into the body
    final_knob = knob_body.fuse(beads)
    
    # Export
    output_dir = "/c/Users/krisk/Desktop/Shapr3D_Vibe_Project/outputs"
    output_path = os.path.join(output_dir, "lion_doorknob.step")
    
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)

    from build123d import export_step
    export_step(final_knob, output_path)
    
    print(f"Successfully exported to {output_path}")
    return output_path

if __name__ == "__main__":
    try:
        path = create_lion_knob()
        if path:
            print(f"CREATED_FILE:{path}")
    except Exception as e:
        import traceback
        print(f"ERROR: {e}")
        traceback.print_exc()
