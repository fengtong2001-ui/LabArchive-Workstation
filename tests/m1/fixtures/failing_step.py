"""Synthetic failing fixture for QA-01 runner self-tests (not part of default M1 suite)."""
import sys

def main():
    print("PASS FIXTURE_START")
    print("FAIL SYNTH_ASSERT | expected 2 got 3")
    raise AssertionError("synthetic failure")


if __name__ == "__main__":
    main()
