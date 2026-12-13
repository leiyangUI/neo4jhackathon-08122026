import sys
from app import capture_voice_memory

if __name__ == "__main__":
    note = " ".join(sys.argv[1:]).strip()
    if note:
        items = capture_voice_memory(note)
        print("Saved:", ", ".join(items))
