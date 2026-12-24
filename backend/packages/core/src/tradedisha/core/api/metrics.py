"""Latency metrics: read summaries, accept browser-side samples."""

from __future__ import annotations

from fastapi import APIRouter, Response

from tradedisha.core.api.deps import State
from tradedisha.core.api.schemas import ClientLatencyIn, HopOut, MarketLatencyIn, MetricsResponse
from tradedisha.core.metrics.latency import HopSummary, hop

router = APIRouter()

MAX_CLIENT_SAMPLES = 2000


def _out(s: HopSummary) -> HopOut:
    return HopOut(hop=s.hop, n=s.n, p50=s.p50, p95=s.p95, p99=s.p99, max=s.max)


@router.get("/metrics", response_model=MetricsResponse)
async def metrics(state: State) -> MetricsResponse:
    return MetricsResponse(
        last_1m=[_out(s) for s in state.latency.summaries(last_ms=60_000)],
        last_15m=[_out(s) for s in state.latency.summaries()],
    )


@router.post("/metrics/client", status_code=204)
async def client_metrics(body: ClientLatencyIn, state: State) -> Response:
    """Take the browser's per-minute latency samples into the backend's hops, per market:
    NSE's under the plain hop names. At most `MAX_CLIENT_SAMPLES` a list."""
    markets: tuple[tuple[str, MarketLatencyIn], ...] = (
        (
            "nse",
            MarketLatencyIn(
                out_to_recv_ms=body.out_to_recv_ms, recv_to_paint_ms=body.recv_to_paint_ms
            ),
        ),
        ("mcx", body.mcx),
        ("shares", body.shares),
        ("spot", body.spot),
    )
    for market, samples in markets:
        for v in samples.out_to_recv_ms[:MAX_CLIENT_SAMPLES]:
            state.latency.record(hop("out_to_recv", market), v)
        for v in samples.recv_to_paint_ms[:MAX_CLIENT_SAMPLES]:
            state.latency.record(hop("recv_to_paint", market), v)
    return Response(status_code=204)
