"""Independent, frozen V2 experiment; never migrate or merge V1 attempts."""
from experiments.formal import main


if __name__ == "__main__":
    raise SystemExit(main(protocol_version=2))
