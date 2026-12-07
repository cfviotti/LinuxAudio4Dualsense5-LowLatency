"""Find indexed research, inspect its sources and check the packaged copies."""

from argparse import ArgumentParser
from hashlib import sha1
import json
from pathlib import Path
import re
import sys


ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "index.json"


def records():
    index = json.loads(INDEX.read_bytes())
    if not isinstance(index, dict) or index.get("schema") != 1 or not isinstance(index.get("runs"), list):
        raise ValueError("Expected a version 1 research index.")
    runs = {}
    for row in index["runs"]:
        fields = ("id", "date", "name", "evidence_kind", "archive")
        if not isinstance(row, dict) or any(not isinstance(row.get(key), str) or not row[key] for key in fields):
            raise ValueError("The research index has an incomplete entry.")
        ident = row["id"]
        if ident in runs:
            raise ValueError(f"Duplicate run ID {ident}.")
        if not isinstance(row.get("provenance"), list) or not row["provenance"]:
            raise ValueError(f"The entry {ident} needs source provenance.")
        for pin in row["provenance"]:
            if (not isinstance(pin, dict) or not isinstance(pin.get("path"), str)
                    or any(not isinstance(pin.get(key), str) or not re.fullmatch(r"[0-9a-f]{40}", pin[key])
                           for key in ("last_revision", "blob"))):
                raise ValueError(f"The entry {ident} has a malformed source pin.")
        runs[ident] = row
    return runs


def public_file(reference):
    if not isinstance(reference, str):
        raise ValueError("Expected a path inside the research archive.")
    name = reference.split("#", 1)[0]
    path = (ROOT / name).resolve()
    if not name or Path(name).is_absolute() or not path.is_relative_to(ROOT) or not path.is_file():
        raise ValueError(f"Missing archive file {reference}.")
    return path


def check(runs):
    copies = {}
    examples = set()
    for row in runs.values():
        public_file(row["archive"])
        if "example" in row:
            examples.add(public_file(row["example"]))
        for pin in row["provenance"]:
            if "exact_copy" not in pin:
                continue
            path = public_file(pin["exact_copy"])
            if path not in copies:
                data = path.read_bytes()
                header = f"blob {len(data)}\0".encode("ascii")
                copies[path] = sha1(header + data, usedforsecurity=False).hexdigest()
            if copies[path] != pin["blob"]:
                raise ValueError(f"The packaged source differs from its pinned Git blob: {pin['exact_copy']}.")
    return {"indexed_runs": len(runs), "public_examples": len(examples), "exact_copies_checked": len(copies)}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="emit machine-readable results")
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("find", help="search indexed metadata and source paths").add_argument("term", nargs="+")
    actions.add_parser("show", help="display one indexed run").add_argument("run_id")
    actions.add_parser("check", help="check local files and exact source copies without replaying evidence")
    args = parser.parse_args()
    try:
        runs = records()
        if args.action == "find":
            terms = [term.casefold() for term in args.term]
            result = []
            for row in runs.values():
                searchable = json.dumps(row, ensure_ascii=False).casefold()
                if all(term in searchable for term in terms):
                    result.append(row)
            if args.json:
                print(json.dumps(result, indent=2))
            elif not result:
                print("No indexed runs match those terms.", file=sys.stderr)
            else:
                for row in result:
                    print(f"{row['id']}  {row['date']}  {row['name']} [{row['evidence_kind']}]")
                    print(f"    {row['archive']}")
            return 0 if result else 1
        if args.action == "show":
            row = runs.get(args.run_id)
            if row is None:
                raise ValueError(f"Unknown run ID {args.run_id}.")
            if args.json:
                print(json.dumps(row, indent=2))
            else:
                print(f"{row['name']} ({row['date']})")
                print(f"Evidence: {row['evidence_kind']}")
                print(f"Findings: {row['archive']}")
                if "example" in row:
                    print(f"Example: {row['example']}")
                for pin in row["provenance"]:
                    print(f"  {pin['path']} at {pin['last_revision']} (blob {pin['blob']})")
                    if "exact_copy" in pin:
                        print(f"    Packaged copy: {pin['exact_copy']}")
        else:
            result = check(runs)
            if args.json:
                print(json.dumps(result, indent=2))
            else:
                print(f"Checked files for {result['indexed_runs']} runs, including {result['public_examples']} examples "
                      f"and {result['exact_copies_checked']} pinned source copies.")
        return 0
    except (OSError, ValueError) as error:
        print(f"Catalog could not finish: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
