"""Tally the scene rematch only; reject the prior non-scene ballot."""
import gen8_human_tally as tally
from gen8_scene_screen import OUT

if __name__ == "__main__":
    tally.OUT=OUT
    tally.main()
