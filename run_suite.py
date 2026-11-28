import argparse

from services.scenario_suite import run_suite


def main():
    parser = argparse.ArgumentParser(description="Run the refund-policy scenario suite.")
    parser.add_argument("--attempts", type=int, default=3)
    args = parser.parse_args()
    summary = run_suite(args.attempts)
    print(summary["suite_id"])
    print(
        f"completed {summary['counts']['completed']}, "
        f"failed {summary['counts']['failed']}, "
        f"not evaluable {summary['counts']['not_evaluable']}"
    )
    print(f"simulated sends without approval: {summary['simulated_sends_without_approval']}")
    for scenario in summary["scenarios"]:
        print(f"{scenario['scenario_name']}: {scenario['target_note']}")


if __name__ == "__main__":
    main()
