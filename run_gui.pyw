import argparse
from pathlib import Path

import codex_chat_exporter_gui


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=Path("codex_chat_exporter.config.json"))
    parser.add_argument("--codex-home", type=Path)
    args = parser.parse_args()
    return codex_chat_exporter_gui.launch_gui(args)


if __name__ == "__main__":
    raise SystemExit(main())
