"""Small hand-made bands for the mast_plan and mast_rule tests: wiki/pipelines/schematic-panels.md"""

from __future__ import annotations


def node(label, legs, kind="switch", **more):
    """A band node whose legs map to strand ids (all as outs)."""
    return dict(kind=kind, label=label, ins={}, outs=dict(legs), **more)


def end(leg_strand, sub):
    return node("", {"E": leg_strand}, kind="end", sub=sub)


def link(src, dst, edge="e", cm=100.0):
    return dict(src=list(src), dst=list(dst), edge=edge, name="", cm=cm)


def track(name, legs, ends, main=False, level=1, band=0, cm=100.0, loop=False, row=0):
    return dict(
        name=name,
        legs=legs,
        ends=ends,
        main=main,
        level=level,
        band=band,
        cm=cm,
        loop=loop,
        row=row,
        trial=[name],
        strands=[],
    )
