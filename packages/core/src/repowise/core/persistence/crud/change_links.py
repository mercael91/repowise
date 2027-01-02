"""Read the stored rows :func:`repowise.core.analysis.change_plan.change_plan` works on."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from repowise.core.analysis.change_ties import (
    DISPATCH_EDGE,
    IGNORED_EDGES,
    StoredLink,
    StoredLinks,
    StoredSymbol,
    ids_to_read,
    scope_of,
)
from repowise.core.evidence.payloads import json_list
from repowise.core.ids import SYMBOL_SEP
from repowise.core.ingestion.symbol_identity import file_of_symbol

from ..models import GraphEdge, GraphNode
from ._shared import _BATCH_SIZE

_COLUMNS = (
    GraphEdge.source_node_id,
    GraphEdge.target_node_id,
    GraphEdge.edge_type,
    GraphEdge.imported_names_json,
    GraphEdge.call_lines_json,
    GraphEdge.resolution_origin,
)


async def get_change_links(
    session: AsyncSession, repository_id: str, target: str, *, parts: Collection[str] = ()
) -> StoredLinks:
    """What the index holds round *target*, a file path or a symbol id. *parts* as in
    ``change_plan``."""
    home = file_of_symbol(target)
    nodes = (
        await session.execute(
            select(GraphNode.node_id, GraphNode.name, GraphNode.kind)
            .where(
                GraphNode.repository_id == repository_id,
                or_(GraphNode.file_path == home, GraphNode.node_id == home),
            )
            .order_by(GraphNode.node_id)
        )
    ).all()
    symbols = tuple(StoredSymbol(i, name or "", kind or "") for i, name, kind in nodes if i != home)
    links: dict[tuple[str, str, str], StoredLink] = {}
    stored = StoredLinks(symbols=symbols, file_indexed=bool(nodes))
    read: set[str] = set()
    while new := sorted(ids_to_read(target, stored, parts=parts) - read):
        read.update(new)
        for link in await _links_round(session, repository_id, new):
            links[link.source, link.target, link.edge_type] = link
        stored = StoredLinks(symbols=symbols, links=tuple(links.values()), file_indexed=True)
    return StoredLinks(
        symbols=symbols,
        links=stored.links,
        file_indexed=bool(nodes),
        same_name=await _same_name(session, repository_id, target, symbols),
    )


async def _links_round(
    session: AsyncSession, repository_id: str, ids: Sequence[str]
) -> list[StoredLink]:
    """Every use of *ids*, and the methods they answer for."""
    out: list[StoredLink] = []
    for start in range(0, len(ids), _BATCH_SIZE):
        batch = ids[start : start + _BATCH_SIZE]
        rows: list[Any] = [
            *await session.execute(
                select(*_COLUMNS).where(
                    GraphEdge.repository_id == repository_id,
                    GraphEdge.target_node_id.in_(batch),
                    GraphEdge.edge_type.not_in(sorted(IGNORED_EDGES)),
                )
            )
        ]
        if methods := [i for i in batch if i.count(SYMBOL_SEP) > 1]:
            rows += await session.execute(
                select(*_COLUMNS).where(
                    GraphEdge.repository_id == repository_id,
                    GraphEdge.source_node_id.in_(methods),
                    GraphEdge.edge_type == DISPATCH_EDGE,
                )
            )
        out += [
            StoredLink(
                source,
                into,
                edge_type,
                tuple(json_list(names) or ()),
                tuple(json_list(lines) or ()),
                origin,
            )
            for source, into, edge_type, names, lines, origin in rows
        ]
    return out


async def _same_name(
    session: AsyncSession, repository_id: str, target: str, symbols: Sequence[StoredSymbol]
) -> int:
    """Symbols of other files with the name of *target*; 0 for a file."""
    scope = scope_of(target, symbols)
    if scope is None or scope.whole_file:
        return 0
    return await session.scalar(
        select(func.count()).where(
            GraphNode.repository_id == repository_id,
            GraphNode.name.in_(scope.names),
            GraphNode.file_path != file_of_symbol(target),
        )
    ) or 0
