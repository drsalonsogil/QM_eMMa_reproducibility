#!/usr/bin/env python3
"""Conservative QM/MM periodic-box validation for AMBER restarts.

Supports ASCII and NetCDF restarts, including pmemd.cuda output.
Does not modify the original restart.
"""

import argparse
import math
import shutil
import subprocess
import tempfile
from pathlib import Path


def get_natoms_topology(path):
    s = Path(path).read_text()
    i = s.find("%FLAG POINTERS")
    if i < 0:
        raise ValueError("AMBER %FLAG POINTERS absent")
    lines = s[i:].splitlines()[2:]
    return int(lines[0].split()[0])


def vec_cross(u, v):
    return (
        u[1] * v[2] - u[2] * v[1],
        u[2] * v[0] - u[0] * v[2],
        u[0] * v[1] - u[1] * v[0],
    )


def dot(u, v):
    return sum(x * y for x, y in zip(u, v))


def norm(u):
    return math.sqrt(dot(u, u))


def parse_amber_ascii_restart(path, natoms):
    """Read a formatted AMBER restart."""
    lines = Path(path).read_text(
        encoding="utf-8"
    ).splitlines()

    if len(lines) < 3:
        raise ValueError("Missing formatted restart records")

    nr = int(lines[1].split()[0])

    if nr != natoms:
        raise ValueError(
            f"Atom-count mismatch: restart={nr}, topology={natoms}"
        )

    vals = [
        float(t.replace("D", "E"))
        for line in lines[2:]
        for t in line.split()
    ]

    if len(vals) < 3 * natoms + 6:
        raise ValueError(
            "No periodic cell in formatted restart"
        )

    xyz = [
        vals[3*i:3*i+3]
        for i in range(natoms)
    ]

    return xyz, vals[-6:]


def extract_netcdf_variables(nc, natoms):
    """Extract coordinates and unit-cell data from NetCDF."""
    import numpy as np

    required = (
        "coordinates",
        "cell_lengths",
        "cell_angles",
    )

    for name in required:
        if name not in nc.variables:
            raise ValueError(
                f"NetCDF restart lacks {name!r}"
            )

    coords = np.asarray(
        nc.variables["coordinates"][:],
        dtype=float
    ).reshape(-1, 3)

    lengths = np.asarray(
        nc.variables["cell_lengths"][:],
        dtype=float
    ).reshape(-1)

    angles = np.asarray(
        nc.variables["cell_angles"][:],
        dtype=float
    ).reshape(-1)

    if coords.shape[0] != natoms:
        raise ValueError(
            f"Atom-count mismatch: "
            f"restart={coords.shape[0]}, topology={natoms}"
        )

    if lengths.size != 3 or angles.size != 3:
        raise ValueError(
            "NetCDF restart has invalid periodic box"
        )

    return coords.tolist(), (
        list(lengths) + list(angles)
    )


def parse_netcdf_restart(path, natoms):
    """Try scipy and netCDF4 readers."""
    errors = []

    try:
        from scipy.io import netcdf_file

        with netcdf_file(
            str(path),
            mode="r",
            mmap=False
        ) as nc:
            return extract_netcdf_variables(
                nc, natoms
            )

    except Exception as exc:
        errors.append(f"scipy: {exc}")

    try:
        from netCDF4 import Dataset

        with Dataset(
            str(path),
            mode="r"
        ) as nc:
            return extract_netcdf_variables(
                nc, natoms
            )

    except Exception as exc:
        errors.append(f"netCDF4: {exc}")

    raise ValueError(
        "Could not parse NetCDF restart: "
        + "; ".join(errors)
    )


def convert_for_validation_only(
    topology, path, natoms
):
    """Use cpptraj to create a temporary ASCII restart."""
    cpptraj = shutil.which("cpptraj")

    if not cpptraj:
        raise ValueError(
            "Need scipy, netCDF4, or Amber cpptraj "
            "to read binary restart"
        )

    with tempfile.TemporaryDirectory(
        prefix="qmemma_boxcheck_"
    ) as td:

        tmp = Path(td) / "boxcheck.rst7"

        input_text = (
            f"trajin {Path(path).resolve()}\n"
            f"trajout {tmp} restart\n"
            "run\n"
        )

        result = subprocess.run(
            [
                cpptraj,
                "-p",
                str(Path(topology).resolve())
            ],
            input=input_text,
            text=True,
            capture_output=True,
        )

        candidates = [
            f for f in Path(td).glob(
                "boxcheck.rst7*"
            )
            if f.is_file() and f.stat().st_size
        ]

        if result.returncode != 0 or not candidates:
            raise ValueError(
                "cpptraj conversion failed: "
                + result.stdout[-1500:]
                + result.stderr[-500:]
            )

        return parse_amber_ascii_restart(
            candidates[0], natoms
        )


def load_restart(topology, path, natoms):
    """Automatically detect restart format."""
    with Path(path).open("rb") as f:
        sig = f.read(8)

    if (
        sig.startswith(b"CDF")
        or sig.startswith(b"\x89HDF")
    ):
        print(
            "[INFO] Detected binary NetCDF "
            "AMBER restart"
        )

        try:
            return parse_netcdf_restart(
                path, natoms
            )

        except ValueError as exc:
            print(
                "[INFO] Native NetCDF reader "
                f"unavailable: {exc}"
            )

            return convert_for_validation_only(
                topology, path, natoms
            )

    try:
        print(
            "[INFO] Reading formatted ASCII "
            "AMBER restart"
        )

        return parse_amber_ascii_restart(
            path, natoms
        )

    except UnicodeDecodeError:
        print(
            "[INFO] Binary restart detected; "
            "trying cpptraj"
        )

        return convert_for_validation_only(
            topology, path, natoms
        )


def main():
    ap = argparse.ArgumentParser()

    ap.add_argument("topology")
    ap.add_argument("restart")

    ap.add_argument(
        "--cutoff",
        type=float,
        default=10.0
    )

    ap.add_argument(
        "--margin",
        type=float,
        default=2.0
    )

    ap.add_argument(
        "--nqm",
        type=int,
        default=22
    )

    args = ap.parse_args()

    natoms = get_natoms_topology(
        args.topology
    )

    all_xyz, abc = load_restart(
        args.topology,
        args.restart,
        natoms
    )

    if not 0 < args.nqm <= natoms:
        raise ValueError(
            "Invalid number of QM atoms"
        )

    # The first 22 atoms are the peptide QM region
    # in this specific ACE-ALA-NME topology.
    xyz = all_xyz[:args.nqm]

    a, b, c, al, be, ga = abc

    if (
        not all(math.isfinite(x) for x in abc)
        or min(a, b, c) <= 0
    ):
        raise ValueError("Invalid unit cell")

    alpha, beta, gamma = [
        math.radians(x)
        for x in (al, be, ga)
    ]

    sa = math.sin(gamma)

    if abs(sa) < 1e-7:
        raise ValueError(
            "Degenerate unit cell"
        )

    # Triclinic lattice vectors
    va = (a, 0.0, 0.0)

    vb = (
        b * math.cos(gamma),
        b * sa,
        0.0
    )

    cx = c * math.cos(beta)

    cy = c * (
        math.cos(alpha)
        - math.cos(beta) * math.cos(gamma)
    ) / sa

    cz2 = c*c - cx*cx - cy*cy

    if cz2 <= 0:
        raise ValueError(
            "Invalid triclinic cell"
        )

    vc = (
        cx,
        cy,
        math.sqrt(cz2)
    )

    # Cell volume and face-to-face heights
    volume = abs(
        dot(va, vec_cross(vb, vc))
    )

    heights = [
        volume / norm(vec_cross(vb, vc)),
        volume / norm(vec_cross(vc, va)),
        volume / norm(vec_cross(va, vb)),
    ]

    available = min(heights) / 2.0

    # QM-region center and maximum radius
    center = [
        sum(x[j] for x in xyz) / len(xyz)
        for j in range(3)
    ]

    qm_radius = max(
        math.sqrt(
            sum(
                (x[j] - center[j])**2
                for j in range(3)
            )
        )
        for x in xyz
    )

    required = (
        qm_radius
        + args.cutoff
        + args.margin
    )

    print()
    print(
        f"Atom count: {natoms}"
    )

    print(
        f"QM atoms: {args.nqm}"
    )

    print(
        f"Cell a,b,c: "
        f"{a:.3f}, {b:.3f}, {c:.3f} A"
    )

    print(
        f"Cell alpha,beta,gamma: "
        f"{al:.3f}, {be:.3f}, {ga:.3f} deg"
    )

    print(
        "Conservative half-min-face-height: "
        f"{available:.3f} A"
    )

    print(
        f"QM radius about centroid: "
        f"{qm_radius:.3f} A"
    )

    print(
        f"QM cutoff: {args.cutoff:.3f} A"
    )

    print(
        f"Safety margin: {args.margin:.3f} A"
    )

    print(
        f"Required: {required:.3f} A"
    )

    print(
        f"Available: {available:.3f} A"
    )

    print()

    if available < required:
        raise SystemExit(
            "[FAIL] Box not safely large enough "
            "for QM/MM"
        )

    print(
        "[PASS] Conservative box check; "
        "SANDER performs the definitive "
        "runtime check"
    )


if __name__ == "__main__":
    try:
        main()
    except (
        ValueError,
        AssertionError,
        OSError
    ) as exc:
        raise SystemExit(
            f"[FAIL] {exc}"
        )
