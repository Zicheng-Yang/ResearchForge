"""Regenerate the synthetic demo projects in demo_data/."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from researchforge.demo_builder import main  # noqa: E402

if __name__ == "__main__":
    main()
