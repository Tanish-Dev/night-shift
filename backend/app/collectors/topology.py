"""Static service topology used by the simulator and the dependency graph."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ServiceSpec:
    name: str
    namespace: str = "shop"
    tier: str = "app"
    kind: str = "service"
    replicas: int = 3
    image: str = ""
    memory_limit_mi: int = 512
    cpu_limit_m: int = 500
    depends_on: tuple[str, ...] = field(default_factory=tuple)


TOPOLOGY: dict[str, ServiceSpec] = {
    s.name: s
    for s in [
        # ── Original shop services ──────────────────────────────────────
        ServiceSpec("api-gateway", tier="edge", replicas=2, image="shop/api-gateway:1.4.0",
                    memory_limit_mi=256, depends_on=("frontend",)),
        ServiceSpec("frontend", tier="edge", replicas=3, image="shop/frontend:2.8.1",
                    memory_limit_mi=384, depends_on=("checkout", "cart", "catalog")),
        ServiceSpec("checkout", tier="app", replicas=4, image="shop/checkout:3.2.0",
                    memory_limit_mi=512, depends_on=("payment", "cart", "postgres")),
        ServiceSpec("cart", tier="app", replicas=3, image="shop/cart:1.9.2",
                    memory_limit_mi=384, depends_on=("redis",)),
        ServiceSpec("catalog", tier="app", replicas=2, image="shop/catalog:2.1.0",
                    memory_limit_mi=384, depends_on=("postgres",)),
        # renamed from "payments" → "payment" to match OTel demo OTEL_SERVICE_NAME
        ServiceSpec("payment", tier="app", replicas=3, image="shop/payment:4.0.3",
                    memory_limit_mi=512, depends_on=("postgres", "kafka")),
        ServiceSpec("postgres", tier="data", kind="database", replicas=1,
                    image="postgres:16.2", memory_limit_mi=2048, cpu_limit_m=2000),
        ServiceSpec("redis", tier="data", kind="cache", replicas=1,
                    image="redis:7.2", memory_limit_mi=512),
        ServiceSpec("kafka", tier="data", kind="broker", replicas=1,
                    image="bitnami/kafka:3.7", memory_limit_mi=1536, cpu_limit_m=1000),

        # ── OTel Astronomy Shop services ────────────────────────────────
        ServiceSpec("product-catalog", tier="app", replicas=1,
                    image="otel-demo:product-catalog", memory_limit_mi=256,
                    depends_on=("postgres",)),
        ServiceSpec("shipping", tier="app", replicas=1,
                    image="otel-demo:shipping", memory_limit_mi=512,
                    depends_on=("quote",)),
        ServiceSpec("quote", tier="app", replicas=1,
                    image="otel-demo:quote", memory_limit_mi=256),
        ServiceSpec("recommendation", tier="app", replicas=1,
                    image="otel-demo:recommendation", memory_limit_mi=500,
                    depends_on=("product-catalog",)),
        ServiceSpec("currency", tier="app", replicas=1,
                    image="otel-demo:currency", memory_limit_mi=256),
        ServiceSpec("email", tier="app", replicas=1,
                    image="otel-demo:email", memory_limit_mi=256),
        ServiceSpec("ad", tier="app", replicas=1,
                    image="otel-demo:ad", memory_limit_mi=300,
                    depends_on=("kafka",)),
        ServiceSpec("fraud-detection", tier="app", replicas=1,
                    image="otel-demo:fraud-detection", memory_limit_mi=512,
                    depends_on=("kafka",)),
        ServiceSpec("image-provider", tier="edge", replicas=1,
                    image="otel-demo:image-provider", memory_limit_mi=256),
        ServiceSpec("frontend-proxy", tier="edge", replicas=1,
                    image="otel-demo:frontend-proxy", memory_limit_mi=256,
                    depends_on=("frontend",)),
        ServiceSpec("load-generator", tier="app", replicas=1,
                    image="otel-demo:load-generator", memory_limit_mi=512,
                    depends_on=("frontend-proxy",)),
    ]
}


NAMESPACES = sorted({s.namespace for s in TOPOLOGY.values()} | {"default", "monitoring"})


def dependents_of(service: str) -> list[str]:
    """Services that would be affected if `service` degrades (direct callers)."""
    return sorted(s.name for s in TOPOLOGY.values() if service in s.depends_on)


def upstream_chain(service: str, _seen: set[str] | None = None) -> list[str]:
    """Transitive dependencies of `service`, nearest first."""
    seen = _seen if _seen is not None else set()
    chain: list[str] = []
    for dep in TOPOLOGY[service].depends_on if service in TOPOLOGY else ():
        if dep in seen:
            continue
        seen.add(dep)
        chain.append(dep)
        chain.extend(upstream_chain(dep, seen))
    return chain


def impact_chain(service: str) -> list[str]:
    """Transitive callers of `service`, i.e. who feels the pain, nearest first."""
    result: list[str] = []
    frontier = [service]
    seen = {service}
    while frontier:
        current = frontier.pop(0)
        for dep in dependents_of(current):
            if dep in seen:
                continue
            seen.add(dep)
            result.append(dep)
            frontier.append(dep)
    return result
