"""Cost arithmetic with explicit assumptions.

No price, GPU power draw or cloud rate is assumed by default. A report is only
produced when the caller supplies every required number; otherwise the result is
marked unavailable. This prevents a placeholder from looking like a measurement.
"""
from __future__ import annotations

import argparse
import json
import math


class CostError(ValueError):
    """A required cost input is missing or invalid."""


def _non_negative(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CostError(f"{name} must be numeric, got {value!r}")
    value = float(value)
    if not math.isfinite(value) or value < 0:
        raise CostError(f"{name} must be finite and >= 0, got {value!r}")
    return value


def gpu_cost(
    gpu_hours: float,
    hourly_usd: float,
    *,
    power_kw: float = 0.0,
    electricity_usd_per_kwh: float = 0.0,
    currency: str = "USD",
) -> dict:
    hours = _non_negative(gpu_hours, "gpu_hours")
    rate = _non_negative(hourly_usd, "hourly_usd")
    power = _non_negative(power_kw, "power_kw")
    electricity_price = _non_negative(electricity_usd_per_kwh, "electricity_usd_per_kwh")
    if not isinstance(currency, str) or not currency.strip():
        raise CostError("currency must be a non-empty string")

    energy_kwh = hours * power
    rental = hours * rate
    electricity = energy_kwh * electricity_price
    return {
        "kind": "gpu",
        "currency": currency.strip(),
        "inputs": {
            "gpu_hours": round(hours, 9),
            "hourly_usd": rate,
            "power_kw": power,
            "electricity_usd_per_kwh": electricity_price,
        },
        "gpu_rental": round(rental, 6),
        "energy_kwh": round(energy_kwh, 6),
        "electricity": round(electricity, 6),
        "total": round(rental + electricity, 6),
        "status": "ok",
    }


def api_cost(
    input_tokens: int,
    output_tokens: int,
    input_usd_per_mtok: float,
    output_usd_per_mtok: float,
    *,
    currency: str = "USD",
) -> dict:
    for name, value in (("input_tokens", input_tokens), ("output_tokens", output_tokens)):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise CostError(f"{name} must be a non-negative integer, got {value!r}")
    in_rate = _non_negative(input_usd_per_mtok, "input_usd_per_mtok")
    out_rate = _non_negative(output_usd_per_mtok, "output_usd_per_mtok")
    if not isinstance(currency, str) or not currency.strip():
        raise CostError("currency must be a non-empty string")

    input_cost = input_tokens / 1_000_000 * in_rate
    output_cost = output_tokens / 1_000_000 * out_rate
    return {
        "kind": "api",
        "currency": currency.strip(),
        "inputs": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "input_usd_per_mtok": in_rate,
            "output_usd_per_mtok": out_rate,
        },
        "input_cost": round(input_cost, 6),
        "output_cost": round(output_cost, 6),
        "total": round(input_cost + output_cost, 6),
        "status": "ok",
    }


def inference_gpu_cost(
    total_latency_s: float,
    hourly_usd: float | None,
    *,
    power_kw: float | None = None,
    electricity_usd_per_kwh: float | None = None,
    currency: str = "USD",
) -> dict:
    if hourly_usd is None:
        return {
            "kind": "gpu",
            "status": "unavailable: gpu_hourly_usd is not configured",
        }
    return gpu_cost(
        _non_negative(total_latency_s, "total_latency_s") / 3600.0,
        hourly_usd,
        power_kw=0.0 if power_kw is None else power_kw,
        electricity_usd_per_kwh=(
            0.0 if electricity_usd_per_kwh is None else electricity_usd_per_kwh
        ),
        currency=currency,
    )


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--gpu-hours", type=float, default=None)
    ap.add_argument("--gpu-hourly-usd", type=float, default=None)
    ap.add_argument("--power-kw", type=float, default=0.0)
    ap.add_argument("--electricity-usd-per-kwh", type=float, default=0.0)
    ap.add_argument("--input-tokens", type=int, default=None)
    ap.add_argument("--output-tokens", type=int, default=None)
    ap.add_argument("--input-usd-per-mtok", type=float, default=None)
    ap.add_argument("--output-usd-per-mtok", type=float, default=None)
    ap.add_argument("--currency", default="USD")
    args = ap.parse_args(argv)

    try:
        if args.gpu_hours is not None or args.gpu_hourly_usd is not None:
            if args.gpu_hours is None or args.gpu_hourly_usd is None:
                raise CostError("--gpu-hours and --gpu-hourly-usd are required together")
            payload = gpu_cost(
                args.gpu_hours,
                args.gpu_hourly_usd,
                power_kw=args.power_kw,
                electricity_usd_per_kwh=args.electricity_usd_per_kwh,
                currency=args.currency,
            )
        elif args.input_tokens is not None or args.output_tokens is not None:
            required = {
                "input_tokens": args.input_tokens,
                "output_tokens": args.output_tokens,
                "input_usd_per_mtok": args.input_usd_per_mtok,
                "output_usd_per_mtok": args.output_usd_per_mtok,
            }
            missing = [key for key, value in required.items() if value is None]
            if missing:
                raise CostError(f"missing API cost input(s): {missing}")
            payload = api_cost(
                args.input_tokens,
                args.output_tokens,
                args.input_usd_per_mtok,
                args.output_usd_per_mtok,
                currency=args.currency,
            )
        else:
            raise CostError("supply GPU cost inputs or API token cost inputs")
    except CostError as e:
        raise SystemExit(f"error: {e}") from e

    print(json.dumps(payload, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
