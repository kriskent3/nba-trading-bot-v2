import build123d
print("dir(build123d):")
print(dir(build123d))

try:
    from build123d import *
    print("\ndir(after import *):")
    print(dir())
except Exception as e:
    print(f"\nImport * failed: {e}")
