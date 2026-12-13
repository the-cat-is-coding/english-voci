import json
import os
import sys
from pathlib import Path
import psycopg2
from psycopg2.extras import execute_values


def load_json(json_path: Path) -> dict:
    with json_path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if "units" not in data or not isinstance(data["units"], list):
        raise ValueError("Invalid JSON format: expected top-level 'units' list.")
    return data


def upsert_unit(cur, title: str, sort_order: int) -> int:
    cur.execute(
        """
        INSERT INTO english_voci_units (title, sort_order)
        VALUES (%s, %s)
        ON CONFLICT (title) DO UPDATE
            SET sort_order = EXCLUDED.sort_order
        RETURNING id;
        """,
        (title, sort_order),
    )
    return cur.fetchone()[0]


def upsert_lesson(cur, unit_id: int, title: str, sort_order: int) -> int:
    cur.execute(
        """
        INSERT INTO english_voci_lessons (unit_id, title, sort_order)
        VALUES (%s, %s, %s)
        ON CONFLICT (unit_id, title) DO UPDATE
            SET sort_order = EXCLUDED.sort_order
        RETURNING id;
        """,
        (unit_id, title, sort_order),
    )
    return cur.fetchone()[0]


def insert_words(cur, lesson_id: int, items: list[dict]) -> int:
    rows = []
    for item in items:
        en = (item.get("en") or "").strip()
        de = (item.get("de") or "").strip()
        if en and de:
            rows.append((lesson_id, de, en))

    if not rows:
        return 0

    execute_values(
        cur,
        """
        INSERT INTO english_voci_words (lesson_id, de, en)
        VALUES %s
        ON CONFLICT (lesson_id, en, de) DO NOTHING;
        """,
        rows,
    )
    return len(rows)


def seed_database(json_path: Path, db_url: str, exclude_units: set[str] | None = None) -> None:
    exclude_units = exclude_units or set()
    data = load_json(json_path)

    unit_count = 0
    lesson_count = 0
    word_count = 0

    with psycopg2.connect(db_url) as conn:
        with conn.cursor() as cur:
            for u_idx, unit_obj in enumerate(data["units"]):
                unit_title = (unit_obj.get("unit") or "").strip()
                if not unit_title or unit_title in exclude_units:
                    continue

                unit_id = upsert_unit(cur, unit_title, sort_order=u_idx)
                unit_count += 1

                for l_idx, lesson_obj in enumerate(unit_obj.get("lessons", [])):
                    lesson_title = (lesson_obj.get("lesson") or "").strip()
                    if not lesson_title:
                        continue

                    lesson_id = upsert_lesson(cur, unit_id, lesson_title, sort_order=l_idx)
                    lesson_count += 1

                    items = lesson_obj.get("items", [])
                    word_count += insert_words(cur, lesson_id, items)

        conn.commit()

    print(
        f"Seed complete: {unit_count} units, {lesson_count} lessons, "
        f"{word_count} word rows processed."
    )


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python seed_english_voci.py <path-to-vocab.json> [--exclude-unit3]")
        sys.exit(1)

    json_path = Path(sys.argv[1])
    if not json_path.exists():
        print(f"Error: File not found: {json_path}")
        sys.exit(1)

    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        print("Error: DATABASE_URL environment variable is not set.")
        sys.exit(1)

    exclude_units = set()
    if "--exclude-unit3" in sys.argv[2:]:
        exclude_units.add("Unit 3: Spoiled for choice")

    seed_database(json_path, db_url, exclude_units=exclude_units)


if __name__ == "__main__":
    main()