"""PyCharm entry point: run this file after loading bizhawk/live.lua."""
import argparse
from pathlib import Path

from mk64_ai.live import run_trial
from mk64_ai.navigation import DIFFICULTIES


def main():
    parser = argparse.ArgumentParser(description="Run P2 AI for a short, bounded trial")
    parser.add_argument("--blocks", type=int, default=100, help="6 frames each; default about 10 game seconds")
    parser.add_argument("--tunnel-test", action="store_true", help="Restore the recorded tunnel test start")
    parser.add_argument("--difficulty", choices=DIFFICULTIES, default="easy")
    parser.add_argument("--steering-policy", choices=("model", "tunnel", "road", "path"), default="path",
                        help="path follows read-only Luigi Raceway path data (USA ROM, 2-player VS)")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    print("BizHawk에서 live.lua를 실행하고 2인 VS 레이스를 준비하세요.")
    print(f"2P AI: {args.steering_policy} 조향 + 주기적 아이템 입력. 시험 후 게임이 일시정지됩니다.")
    run_trial(root / "models/luigi_vs_v2/model.npz", root / "runtime/live", args.blocks,
              item_policy="pulse", steering_policy=args.steering_policy, difficulty=args.difficulty,
              start_state="8a99fcc92eb6439686fd46d724789a22_start.State" if args.tunnel_test else None)


if __name__ == "__main__":
    main()
