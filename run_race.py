"""PyCharm: run a single bounded race from the current game state."""
import argparse
import json
from pathlib import Path

from mk64_ai.evaluation import summarize
from mk64_ai.live import run_trial
from mk64_ai.navigation import DIFFICULTIES


def main():
    parser = argparse.ArgumentParser(description="P2 path controller until finish or time limit")
    parser.add_argument("--seconds", type=int, default=300, choices=range(1,301), metavar="1..300")
    parser.add_argument("--headless", action="store_true", help="Start immediately without the control panel")
    parser.add_argument("--difficulty", choices=DIFFICULTIES, default="hard",
                        help="easy: stable; normal: competitive; hard: fastest target speed (default)")
    start = parser.add_mutually_exclusive_group()
    start.add_argument("--start-state", help="Saved trial start basename; omit to use current race")
    start.add_argument("--grid-test", action="store_true", help="Restore the saved stationary starting-grid test")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    if not args.headless:
        from mk64_ai.panel import launch
        launch(root, args.seconds,
               "5f928426d2014ed18b3cd6a08daf7fa7_start.State" if args.grid_test else args.start_state,
               difficulty=args.difficulty)
        return
    print("최신 live.lua를 다시 불러오고 Luigi Raceway 2인 VS를 준비하세요.")
    print(f"난이도: {args.difficulty}. 완주 시 결과 화면으로 진행하며, 제한 시간에는 일시정지합니다.")
    print("중단: Ctrl+C / PyCharm 중단 버튼.")
    result = run_trial(root / "models/luigi_vs_v2/model.npz", root / "runtime/live",
                       blocks=args.seconds*10, item_policy="pulse", steering_policy="path", difficulty=args.difficulty,
                       start_state="5f928426d2014ed18b3cd6a08daf7fa7_start.State" if args.grid_test else args.start_state)
    trial = root / "runtime/live/trials" / result["run_id"]
    report = summarize(trial)
    (trial / "evaluation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    print("결과:", trial / "evaluation.json")


if __name__ == "__main__":
    main()
