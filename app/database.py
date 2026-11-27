import json
import sqlite3
from collections import defaultdict
from datetime import date as dt_date, datetime, timedelta
from typing import Any, Dict, List, Optional

from app.config import DATA_DIR, DB_PATH, DEFAULT_DAILY_CALORIES

ACTIVITY_MULTIPLIERS = {
    "sedentary": 1.2,
    "light": 1.375,
    "moderate": 1.55,
    "active": 1.725,
    "very_active": 1.9,
}

GOAL_CALORIE_FACTORS = {
    "lose": 0.85,
    "maintain": 1.0,
    "gain": 1.15,
}

GOAL_MACRO_SPLITS = {
    "lose": (0.30, 0.30, 0.40),
    "maintain": (0.25, 0.30, 0.45),
    "gain": (0.25, 0.25, 0.50),
}

DEFAULT_PROFILE = {
    "height_cm": 170.0,
    "weight_kg": 70.0,
    "age": 30,
    "gender": "male",
    "activity": "moderate",
    "goal": "maintain",
}


def calculate_mifflin_norms(profile: Dict[str, Any]) -> Dict[str, int]:
    weight = float(profile["weight_kg"])
    height = float(profile["height_cm"])
    age = int(profile["age"])
    gender = profile["gender"]
    activity = profile["activity"]
    goal = profile["goal"]

    bmr = 10.0 * weight + 6.25 * height - 5.0 * age + (5.0 if gender == "male" else -161.0)
    tdee = bmr * ACTIVITY_MULTIPLIERS.get(activity, 1.55)
    target_calories = max(1200, int(round(tdee * GOAL_CALORIE_FACTORS.get(goal, 1.0))))

    p_pct, f_pct, c_pct = GOAL_MACRO_SPLITS.get(goal, (0.25, 0.30, 0.45))
    protein_g = int(round((target_calories * p_pct) / 4.0))
    fat_g = int(round((target_calories * f_pct) / 9.0))
    carbs_g = int(round((target_calories * c_pct) / 4.0))
    water_ml = max(1500, int(round((weight * 30.0) / 50.0) * 50))

    return {
        "bmr": int(round(bmr)),
        "tdee": int(round(tdee)),
        "daily_goal": target_calories,
        "protein_goal": protein_g,
        "fat_goal": fat_g,
        "carbs_goal": carbs_g,
        "water_goal_ml": water_ml,
    }


def _get_connection() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _table_columns(conn: sqlite3.Connection, table: str) -> set:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def init_db() -> None:
    with _get_connection() as conn:
        # meals
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS meals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL DEFAULT 'default',
                meal_date TEXT NOT NULL,
                meal_type TEXT NOT NULL DEFAULT 'lunch',
                created_at TEXT NOT NULL,
                comment TEXT NOT NULL DEFAULT '',
                calories REAL NOT NULL,
                protein_g REAL NOT NULL,
                fat_g REAL NOT NULL,
                carbs_g REAL NOT NULL,
                items_json TEXT NOT NULL,
                warnings_json TEXT NOT NULL DEFAULT '[]'
            )
            """
        )
        m_cols = _table_columns(conn, "meals")
        if "meal_type" not in m_cols:
            conn.execute("ALTER TABLE meals ADD COLUMN meal_type TEXT NOT NULL DEFAULT 'lunch'")
        if "user_id" not in m_cols:
            conn.execute("ALTER TABLE meals ADD COLUMN user_id TEXT NOT NULL DEFAULT 'default'")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_meals_user_date ON meals (user_id, meal_date)")

        # settings (migrate to user_id composite PK if legacy)
        s_cols = _table_columns(conn, "settings")
        if s_cols and "user_id" not in s_cols:
            conn.execute(
                """
                CREATE TABLE settings_v2 (
                    user_id TEXT NOT NULL DEFAULT 'default',
                    key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    PRIMARY KEY (user_id, key)
                )
                """
            )
            conn.execute("INSERT OR IGNORE INTO settings_v2 (user_id, key, value) SELECT 'default', key, value FROM settings")
            conn.execute("DROP TABLE settings")
            conn.execute("ALTER TABLE settings_v2 RENAME TO settings")
        else:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    user_id TEXT NOT NULL DEFAULT 'default',
                    key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    PRIMARY KEY (user_id, key)
                )
                """
            )

        # profile
        p_cols = _table_columns(conn, "profile")
        if p_cols and "user_id" not in p_cols:
            conn.execute(
                """
                CREATE TABLE profile_v2 (
                    user_id TEXT PRIMARY KEY,
                    height_cm REAL NOT NULL,
                    weight_kg REAL NOT NULL,
                    age INTEGER NOT NULL,
                    gender TEXT NOT NULL,
                    activity TEXT NOT NULL,
                    goal TEXT NOT NULL,
                    protein_goal INTEGER NOT NULL,
                    fat_goal INTEGER NOT NULL,
                    carbs_goal INTEGER NOT NULL,
                    water_goal_ml INTEGER NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO profile_v2 (
                    user_id, height_cm, weight_kg, age, gender, activity, goal,
                    protein_goal, fat_goal, carbs_goal, water_goal_ml, updated_at
                )
                SELECT 'default', height_cm, weight_kg, age, gender, activity, goal,
                       protein_goal, fat_goal, carbs_goal, water_goal_ml, updated_at
                FROM profile
                """
            )
            conn.execute("DROP TABLE profile")
            conn.execute("ALTER TABLE profile_v2 RENAME TO profile")
        else:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS profile (
                    user_id TEXT PRIMARY KEY,
                    height_cm REAL NOT NULL,
                    weight_kg REAL NOT NULL,
                    age INTEGER NOT NULL,
                    gender TEXT NOT NULL,
                    activity TEXT NOT NULL,
                    goal TEXT NOT NULL,
                    protein_goal INTEGER NOT NULL,
                    fat_goal INTEGER NOT NULL,
                    carbs_goal INTEGER NOT NULL,
                    water_goal_ml INTEGER NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )

        # water_logs
        w_cols = _table_columns(conn, "water_logs")
        if w_cols and "user_id" not in w_cols:
            conn.execute(
                """
                CREATE TABLE water_logs_v2 (
                    user_id TEXT NOT NULL DEFAULT 'default',
                    log_date TEXT NOT NULL,
                    amount_ml INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (user_id, log_date)
                )
                """
            )
            conn.execute(
                "INSERT OR IGNORE INTO water_logs_v2 (user_id, log_date, amount_ml, updated_at) "
                "SELECT 'default', log_date, amount_ml, updated_at FROM water_logs"
            )
            conn.execute("DROP TABLE water_logs")
            conn.execute("ALTER TABLE water_logs_v2 RENAME TO water_logs")
        else:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS water_logs (
                    user_id TEXT NOT NULL DEFAULT 'default',
                    log_date TEXT NOT NULL,
                    amount_ml INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (user_id, log_date)
                )
                """
            )

        # weight_logs
        wt_cols = _table_columns(conn, "weight_logs")
        if wt_cols and "user_id" not in wt_cols:
            conn.execute(
                """
                CREATE TABLE weight_logs_v2 (
                    user_id TEXT NOT NULL DEFAULT 'default',
                    log_date TEXT NOT NULL,
                    weight_kg REAL NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (user_id, log_date)
                )
                """
            )
            conn.execute(
                "INSERT OR IGNORE INTO weight_logs_v2 (user_id, log_date, weight_kg, updated_at) "
                "SELECT 'default', log_date, weight_kg, updated_at FROM weight_logs"
            )
            conn.execute("DROP TABLE weight_logs")
            conn.execute("ALTER TABLE weight_logs_v2 RENAME TO weight_logs")
        else:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS weight_logs (
                    user_id TEXT NOT NULL DEFAULT 'default',
                    log_date TEXT NOT NULL,
                    weight_kg REAL NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (user_id, log_date)
                )
                """
            )

        # favorites
        f_cols = _table_columns(conn, "favorites")
        if f_cols and "user_id" not in f_cols:
            conn.execute(
                """
                CREATE TABLE favorites_v2 (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL DEFAULT 'default',
                    name TEXT NOT NULL,
                    weight_g REAL NOT NULL,
                    calories REAL NOT NULL,
                    protein_g REAL NOT NULL,
                    fat_g REAL NOT NULL,
                    carbs_g REAL NOT NULL,
                    ingredients_json TEXT NOT NULL DEFAULT '[]',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    UNIQUE (user_id, name)
                )
                """
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO favorites_v2 (
                    user_id, name, weight_g, calories, protein_g, fat_g, carbs_g,
                    ingredients_json, notes, created_at
                )
                SELECT 'default', name, weight_g, calories, protein_g, fat_g, carbs_g,
                       ingredients_json, notes, created_at
                FROM favorites
                """
            )
            conn.execute("DROP TABLE favorites")
            conn.execute("ALTER TABLE favorites_v2 RENAME TO favorites")
        else:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS favorites (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL DEFAULT 'default',
                    name TEXT NOT NULL,
                    weight_g REAL NOT NULL,
                    calories REAL NOT NULL,
                    protein_g REAL NOT NULL,
                    fat_g REAL NOT NULL,
                    carbs_g REAL NOT NULL,
                    ingredients_json TEXT NOT NULL DEFAULT '[]',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    UNIQUE (user_id, name)
                )
                """
            )

        # ai_usage
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ai_usage (
                user_key TEXT NOT NULL,
                usage_date TEXT NOT NULL,
                request_count INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (user_key, usage_date)
            )
            """
        )

        # chat_messages (persistent AI chat history per user)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL DEFAULT 'default',
                role TEXT NOT NULL,
                text TEXT NOT NULL,
                provider TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_chat_user ON chat_messages (user_id, id)")
        conn.commit()


def get_daily_goal(user_id: str = "default") -> int:
    with _get_connection() as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE user_id = ? AND key = 'daily_goal'",
            (user_id,),
        ).fetchone()
        if not row:
            return DEFAULT_DAILY_CALORIES
        try:
            return int(row["value"])
        except ValueError:
            return DEFAULT_DAILY_CALORIES


def set_daily_goal(goal: int, user_id: str = "default") -> int:
    with _get_connection() as conn:
        conn.execute(
            """
            INSERT INTO settings (user_id, key, value) VALUES (?, 'daily_goal', ?)
            ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value
            """,
            (user_id, str(goal)),
        )
        conn.commit()
    return goal


def get_ai_provider(user_id: str = "default") -> str:
    with _get_connection() as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE user_id = ? AND key = 'ai_provider'",
            (user_id,),
        ).fetchone()
    return row["value"] if row and row["value"] else "auto"


def set_ai_provider(provider: str, user_id: str = "default") -> str:
    with _get_connection() as conn:
        conn.execute(
            """
            INSERT INTO settings (user_id, key, value) VALUES (?, 'ai_provider', ?)
            ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value
            """,
            (user_id, provider),
        )
        conn.commit()
    return provider


def get_profile(user_id: str = "default") -> Dict[str, Any]:
    with _get_connection() as conn:
        row = conn.execute("SELECT * FROM profile WHERE user_id = ?", (user_id,)).fetchone()
    if not row:
        norms = calculate_mifflin_norms(DEFAULT_PROFILE)
        return {
            **DEFAULT_PROFILE,
            **norms,
            "daily_goal": get_daily_goal(user_id),
            "is_configured": False,
        }
    data = {
        "height_cm": row["height_cm"],
        "weight_kg": row["weight_kg"],
        "age": row["age"],
        "gender": row["gender"],
        "activity": row["activity"],
        "goal": row["goal"],
    }
    norms = calculate_mifflin_norms(data)
    return {
        **data,
        "bmr": norms["bmr"],
        "tdee": norms["tdee"],
        "daily_goal": get_daily_goal(user_id),
        "protein_goal": row["protein_goal"],
        "fat_goal": row["fat_goal"],
        "carbs_goal": row["carbs_goal"],
        "water_goal_ml": row["water_goal_ml"],
        "is_configured": True,
    }


def save_profile(profile_data: Dict[str, Any], user_id: str = "default") -> Dict[str, Any]:
    norms = calculate_mifflin_norms(profile_data)
    now = datetime.now().isoformat(timespec="seconds")
    with _get_connection() as conn:
        conn.execute(
            """
            INSERT INTO profile (
                user_id, height_cm, weight_kg, age, gender, activity, goal,
                protein_goal, fat_goal, carbs_goal, water_goal_ml, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                height_cm = excluded.height_cm,
                weight_kg = excluded.weight_kg,
                age = excluded.age,
                gender = excluded.gender,
                activity = excluded.activity,
                goal = excluded.goal,
                protein_goal = excluded.protein_goal,
                fat_goal = excluded.fat_goal,
                carbs_goal = excluded.carbs_goal,
                water_goal_ml = excluded.water_goal_ml,
                updated_at = excluded.updated_at
            """,
            (
                user_id,
                profile_data["height_cm"],
                profile_data["weight_kg"],
                profile_data["age"],
                profile_data["gender"],
                profile_data["activity"],
                profile_data["goal"],
                norms["protein_goal"],
                norms["fat_goal"],
                norms["carbs_goal"],
                norms["water_goal_ml"],
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO settings (user_id, key, value) VALUES (?, 'daily_goal', ?)
            ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value
            """,
            (user_id, str(norms["daily_goal"])),
        )
        conn.commit()
    return get_profile(user_id)


def _sum_items(items: List[Dict[str, Any]]) -> Dict[str, float]:
    return {
        "calories": round(sum(float(i.get("calories", 0)) for i in items), 1),
        "protein_g": round(sum(float(i.get("protein_g", 0)) for i in items), 1),
        "fat_g": round(sum(float(i.get("fat_g", 0)) for i in items), 1),
        "carbs_g": round(sum(float(i.get("carbs_g", 0)) for i in items), 1),
    }


def add_meal(
    meal_date: str,
    meal_type: str,
    comment: str,
    items: List[Dict[str, Any]],
    warnings: List[str],
    totals: Optional[Dict[str, float]] = None,
    user_id: str = "default",
) -> Dict[str, Any]:
    calc_totals = totals or _sum_items(items)
    created_at = datetime.now().isoformat(timespec="seconds")
    with _get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO meals (
                user_id, meal_date, meal_type, created_at, comment,
                calories, protein_g, fat_g, carbs_g,
                items_json, warnings_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                meal_date,
                meal_type,
                created_at,
                comment,
                calc_totals["calories"],
                calc_totals["protein_g"],
                calc_totals["fat_g"],
                calc_totals["carbs_g"],
                json.dumps(items, ensure_ascii=False),
                json.dumps(warnings, ensure_ascii=False),
            ),
        )
        meal_id = cursor.lastrowid
        conn.commit()

    return {
        "id": meal_id,
        "date": meal_date,
        "meal_type": meal_type,
        "created_at": created_at,
        "comment": comment,
        "totals": calc_totals,
        "items": items,
        "warnings": warnings,
    }


def update_meal(
    meal_id: int,
    items: List[Dict[str, Any]],
    meal_type: Optional[str] = None,
    comment: Optional[str] = None,
    user_id: str = "default",
) -> Optional[Dict[str, Any]]:
    with _get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM meals WHERE id = ? AND user_id = ?", (meal_id, user_id)
        ).fetchone()
        if not row:
            return None

        if not items:
            conn.execute("DELETE FROM meals WHERE id = ? AND user_id = ?", (meal_id, user_id))
            conn.commit()
            return {"deleted": True, "id": meal_id}

        calc_totals = _sum_items(items)
        new_type = meal_type or row["meal_type"]
        new_comment = row["comment"] if comment is None else comment

        conn.execute(
            """
            UPDATE meals
            SET meal_type = ?, comment = ?,
                calories = ?, protein_g = ?, fat_g = ?, carbs_g = ?,
                items_json = ?
            WHERE id = ? AND user_id = ?
            """,
            (
                new_type,
                new_comment,
                calc_totals["calories"],
                calc_totals["protein_g"],
                calc_totals["fat_g"],
                calc_totals["carbs_g"],
                json.dumps(items, ensure_ascii=False),
                meal_id,
                user_id,
            ),
        )
        conn.commit()

    return {
        "id": meal_id,
        "date": row["meal_date"],
        "meal_type": new_type,
        "created_at": row["created_at"],
        "comment": new_comment,
        "totals": calc_totals,
        "items": items,
        "warnings": json.loads(row["warnings_json"]),
    }


def get_diary_by_date(meal_date: str, user_id: str = "default") -> Dict[str, Any]:
    with _get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, meal_date, meal_type, created_at, comment,
                   calories, protein_g, fat_g, carbs_g,
                   items_json, warnings_json
            FROM meals
            WHERE user_id = ? AND meal_date = ?
            ORDER BY id DESC
            """,
            (user_id, meal_date),
        ).fetchall()

    meals = []
    total_cal = total_pro = total_fat = total_carbs = 0.0

    for row in rows:
        total_cal += row["calories"]
        total_pro += row["protein_g"]
        total_fat += row["fat_g"]
        total_carbs += row["carbs_g"]
        meals.append(
            {
                "id": row["id"],
                "date": row["meal_date"],
                "meal_type": row["meal_type"] or "lunch",
                "created_at": row["created_at"],
                "comment": row["comment"],
                "totals": {
                    "calories": round(row["calories"], 1),
                    "protein_g": round(row["protein_g"], 1),
                    "fat_g": round(row["fat_g"], 1),
                    "carbs_g": round(row["carbs_g"], 1),
                },
                "items": json.loads(row["items_json"]),
                "warnings": json.loads(row["warnings_json"]),
            }
        )

    profile = get_profile(user_id)
    water = get_water_by_date(meal_date, user_id)
    return {
        "date": meal_date,
        "daily_goal": profile["daily_goal"],
        "macro_goals": {
            "protein_g": profile["protein_goal"],
            "fat_g": profile["fat_goal"],
            "carbs_g": profile["carbs_goal"],
        },
        "water": water,
        "totals": {
            "calories": round(total_cal, 1),
            "protein_g": round(total_pro, 1),
            "fat_g": round(total_fat, 1),
            "carbs_g": round(total_carbs, 1),
        },
        "meals": meals,
    }


def delete_meal(meal_id: int, user_id: str = "default") -> bool:
    with _get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM meals WHERE id = ? AND user_id = ?", (meal_id, user_id)
        )
        conn.commit()
        return cursor.rowcount > 0


# --- Water tracker ---
def get_water_by_date(log_date: str, user_id: str = "default") -> Dict[str, int]:
    profile = get_profile(user_id)
    goal_ml = profile["water_goal_ml"]
    with _get_connection() as conn:
        row = conn.execute(
            "SELECT amount_ml FROM water_logs WHERE user_id = ? AND log_date = ?",
            (user_id, log_date),
        ).fetchone()
    amount = int(row["amount_ml"]) if row else 0
    return {"date": log_date, "amount_ml": amount, "goal_ml": goal_ml}


def add_water(log_date: str, delta_ml: int, user_id: str = "default") -> Dict[str, int]:
    now = datetime.now().isoformat(timespec="seconds")
    with _get_connection() as conn:
        row = conn.execute(
            "SELECT amount_ml FROM water_logs WHERE user_id = ? AND log_date = ?",
            (user_id, log_date),
        ).fetchone()
        current = int(row["amount_ml"]) if row else 0
        new_amount = max(0, min(10000, current + delta_ml))
        conn.execute(
            """
            INSERT INTO water_logs (user_id, log_date, amount_ml, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, log_date) DO UPDATE SET
                amount_ml = excluded.amount_ml,
                updated_at = excluded.updated_at
            """,
            (user_id, log_date, new_amount, now),
        )
        conn.commit()
    return get_water_by_date(log_date, user_id)


# --- Weight tracker ---
def log_weight(log_date: str, weight_kg: float, user_id: str = "default") -> Dict[str, Any]:
    now = datetime.now().isoformat(timespec="seconds")
    rounded = round(float(weight_kg), 1)
    with _get_connection() as conn:
        conn.execute(
            """
            INSERT INTO weight_logs (user_id, log_date, weight_kg, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, log_date) DO UPDATE SET
                weight_kg = excluded.weight_kg,
                updated_at = excluded.updated_at
            """,
            (user_id, log_date, rounded, now),
        )
        conn.commit()
    return {"date": log_date, "weight_kg": rounded}


def get_weight_history(days: int = 90, user_id: str = "default") -> Dict[str, Any]:
    since = (dt_date.today() - timedelta(days=days)).isoformat()
    with _get_connection() as conn:
        rows = conn.execute(
            """
            SELECT log_date, weight_kg
            FROM weight_logs
            WHERE user_id = ? AND log_date >= ?
            ORDER BY log_date ASC
            """,
            (user_id, since),
        ).fetchall()
    entries = [{"date": r["log_date"], "weight_kg": r["weight_kg"]} for r in rows]
    latest = entries[-1]["weight_kg"] if entries else None
    delta = round(entries[-1]["weight_kg"] - entries[0]["weight_kg"], 1) if len(entries) >= 2 else 0.0
    return {"entries": entries, "latest_kg": latest, "delta_kg": delta}


def delete_weight(log_date: str, user_id: str = "default") -> bool:
    with _get_connection() as conn:
        cur = conn.execute(
            "DELETE FROM weight_logs WHERE user_id = ? AND log_date = ?", (user_id, log_date)
        )
        conn.commit()
        return cur.rowcount > 0


# --- Favorites & Frequent dishes ---
def list_favorites(user_id: str = "default") -> List[Dict[str, Any]]:
    with _get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM favorites WHERE user_id = ? ORDER BY id DESC", (user_id,)
        ).fetchall()
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "weight_g": r["weight_g"],
            "calories": r["calories"],
            "protein_g": r["protein_g"],
            "fat_g": r["fat_g"],
            "carbs_g": r["carbs_g"],
            "ingredients": json.loads(r["ingredients_json"]),
            "notes": r["notes"],
        }
        for r in rows
    ]


def add_favorite(item: Dict[str, Any], user_id: str = "default") -> Dict[str, Any]:
    now = datetime.now().isoformat(timespec="seconds")
    name = item["name"].strip()
    with _get_connection() as conn:
        conn.execute(
            """
            INSERT INTO favorites (
                user_id, name, weight_g, calories, protein_g, fat_g, carbs_g,
                ingredients_json, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, name) DO UPDATE SET
                weight_g = excluded.weight_g,
                calories = excluded.calories,
                protein_g = excluded.protein_g,
                fat_g = excluded.fat_g,
                carbs_g = excluded.carbs_g,
                ingredients_json = excluded.ingredients_json,
                notes = excluded.notes
            """,
            (
                user_id,
                name,
                item["weight_g"],
                item["calories"],
                item["protein_g"],
                item["fat_g"],
                item["carbs_g"],
                json.dumps(item.get("ingredients", []), ensure_ascii=False),
                item.get("notes", ""),
                now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM favorites WHERE user_id = ? AND name = ?", (user_id, name)
        ).fetchone()
        conn.commit()
    return {
        "id": row["id"],
        "name": row["name"],
        "weight_g": row["weight_g"],
        "calories": row["calories"],
        "protein_g": row["protein_g"],
        "fat_g": row["fat_g"],
        "carbs_g": row["carbs_g"],
        "ingredients": json.loads(row["ingredients_json"]),
        "notes": row["notes"],
    }


def delete_favorite(fav_id: int, user_id: str = "default") -> bool:
    with _get_connection() as conn:
        cur = conn.execute(
            "DELETE FROM favorites WHERE id = ? AND user_id = ?", (fav_id, user_id)
        )
        conn.commit()
        return cur.rowcount > 0


def list_frequent_dishes(limit: int = 8, user_id: str = "default") -> List[Dict[str, Any]]:
    with _get_connection() as conn:
        rows = conn.execute(
            "SELECT items_json FROM meals WHERE user_id = ? ORDER BY id DESC LIMIT 200",
            (user_id,),
        ).fetchall()

    counts: Dict[str, int] = defaultdict(int)
    latest_item: Dict[str, Dict[str, Any]] = {}

    for row in rows:
        try:
            items = json.loads(row["items_json"])
        except Exception:
            continue
        for item in items:
            name = str(item.get("name", "")).strip()
            if not name:
                continue
            key = name.lower()
            counts[key] += 1
            if key not in latest_item:
                latest_item[key] = {
                    "name": name,
                    "weight_g": item.get("weight_g", 0),
                    "calories": item.get("calories", 0),
                    "protein_g": item.get("protein_g", 0),
                    "fat_g": item.get("fat_g", 0),
                    "carbs_g": item.get("carbs_g", 0),
                    "ingredients": item.get("ingredients", []),
                    "notes": item.get("notes", ""),
                }

    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
    return [{**latest_item[key], "count": cnt} for key, cnt in ranked]


# --- History & Analytics ---
def get_history_stats(days: int = 7, user_id: str = "default") -> Dict[str, Any]:
    days = max(1, min(90, int(days)))
    today = dt_date.today()
    start = today - timedelta(days=days - 1)
    start_iso = start.isoformat()
    end_iso = today.isoformat()

    with _get_connection() as conn:
        rows = conn.execute(
            """
            SELECT meal_date,
                   SUM(calories) AS calories,
                   SUM(protein_g) AS protein_g,
                   SUM(fat_g) AS fat_g,
                   SUM(carbs_g) AS carbs_g,
                   COUNT(*) AS meals_count
            FROM meals
            WHERE user_id = ? AND meal_date BETWEEN ? AND ?
            GROUP BY meal_date
            """,
            (user_id, start_iso, end_iso),
        ).fetchall()

    by_date = {r["meal_date"]: r for r in rows}
    series = []
    tot_cal = tot_pro = tot_fat = tot_carbs = 0.0
    active_days = 0

    for offset in range(days):
        d = (start + timedelta(days=offset)).isoformat()
        row = by_date.get(d)
        cal = round(float(row["calories"]), 1) if row else 0.0
        pro = round(float(row["protein_g"]), 1) if row else 0.0
        fat = round(float(row["fat_g"]), 1) if row else 0.0
        carbs = round(float(row["carbs_g"]), 1) if row else 0.0
        cnt = int(row["meals_count"]) if row else 0
        if cnt > 0:
            active_days += 1
        tot_cal += cal
        tot_pro += pro
        tot_fat += fat
        tot_carbs += carbs
        series.append(
            {
                "date": d,
                "calories": cal,
                "protein_g": pro,
                "fat_g": fat,
                "carbs_g": carbs,
                "meals_count": cnt,
            }
        )

    denom = active_days if active_days > 0 else 1
    return {
        "days": days,
        "daily_goal": get_daily_goal(user_id),
        "active_days": active_days,
        "series": series,
        "totals": {
            "calories": round(tot_cal, 1),
            "protein_g": round(tot_pro, 1),
            "fat_g": round(tot_fat, 1),
            "carbs_g": round(tot_carbs, 1),
        },
        "averages": {
            "calories": round(tot_cal / denom, 1) if active_days else 0.0,
            "protein_g": round(tot_pro / denom, 1) if active_days else 0.0,
            "fat_g": round(tot_fat / denom, 1) if active_days else 0.0,
            "carbs_g": round(tot_carbs / denom, 1) if active_days else 0.0,
        },
    }


# --- Streak & Achievements ---
def get_streak_and_achievements(user_id: str = "default") -> Dict[str, Any]:
    with _get_connection() as conn:
        date_rows = conn.execute(
            "SELECT DISTINCT meal_date FROM meals WHERE user_id = ? ORDER BY meal_date ASC",
            (user_id,),
        ).fetchall()
        total_meals = int(
            conn.execute("SELECT COUNT(*) FROM meals WHERE user_id = ?", (user_id,)).fetchone()[0]
        )
        fav_count = int(
            conn.execute("SELECT COUNT(*) FROM favorites WHERE user_id = ?", (user_id,)).fetchone()[0]
        )
        weight_count = int(
            conn.execute("SELECT COUNT(*) FROM weight_logs WHERE user_id = ?", (user_id,)).fetchone()[0]
        )
        profile = get_profile(user_id)
        water_goal = profile["water_goal_ml"]
        water_goal_days = int(
            conn.execute(
                "SELECT COUNT(*) FROM water_logs WHERE user_id = ? AND amount_ml >= ?",
                (user_id, water_goal),
            ).fetchone()[0]
        )

    dates = []
    for r in date_rows:
        try:
            dates.append(dt_date.fromisoformat(r["meal_date"]))
        except ValueError:
            pass

    date_set = set(dates)
    today = dt_date.today()
    anchor = today if today in date_set else (today - timedelta(days=1))
    current_streak = 0
    cursor = anchor
    while cursor in date_set:
        current_streak += 1
        cursor -= timedelta(days=1)

    best_streak = 0
    run = 0
    prev: Optional[dt_date] = None
    for d in dates:
        if prev is not None and (d - prev).days == 1:
            run += 1
        else:
            run = 1
        best_streak = max(best_streak, run)
        prev = d

    achievements = [
        {"id": "first_meal", "title": "Первый шаг", "description": "Сохраните первый приём пищи", "unlocked": total_meals >= 1, "progress": f"{min(total_meals, 1)}/1"},
        {"id": "streak_3", "title": "3 дня подряд", "description": "Ведите дневник 3 дня без перерыва", "unlocked": best_streak >= 3, "progress": f"{min(best_streak, 3)}/3"},
        {"id": "streak_7", "title": "Неделя в строю", "description": "Серия из 7 дней подряд", "unlocked": best_streak >= 7, "progress": f"{min(best_streak, 7)}/7"},
        {"id": "water_goal", "title": "Водный баланс", "description": "Выполните дневную норму воды", "unlocked": water_goal_days >= 1, "progress": f"{min(water_goal_days, 1)}/1"},
        {"id": "weight_logged", "title": "Контроль веса", "description": "Добавьте первую запись веса", "unlocked": weight_count >= 1, "progress": f"{min(weight_count, 1)}/1"},
        {"id": "favorite_added", "title": "Любимое меню", "description": "Сохраните блюдо в избранное", "unlocked": fav_count >= 1, "progress": f"{min(fav_count, 1)}/1"},
        {"id": "meals_10", "title": "Осознанное питание", "description": "Сохраните 10 приёмов пищи", "unlocked": total_meals >= 10, "progress": f"{min(total_meals, 10)}/10"},
    ]

    return {
        "current_streak": current_streak,
        "best_streak": best_streak,
        "total_meals": total_meals,
        "water_goal_days": water_goal_days,
        "achievements": achievements,
    }


# --- Daily per-user AI rate limit ---
def get_ai_usage(user_key: str, limit: int) -> Dict[str, Any]:
    today = dt_date.today().isoformat()
    with _get_connection() as conn:
        row = conn.execute(
            "SELECT request_count FROM ai_usage WHERE user_key = ? AND usage_date = ?",
            (user_key, today),
        ).fetchone()
    used = int(row["request_count"]) if row else 0
    return {
        "date": today,
        "used": used,
        "limit": limit,
        "remaining": max(0, limit - used),
    }


def consume_ai_quota(user_key: str, limit: int) -> Dict[str, Any]:
    today = dt_date.today().isoformat()
    now = datetime.now().isoformat(timespec="seconds")
    with _get_connection() as conn:
        row = conn.execute(
            "SELECT request_count FROM ai_usage WHERE user_key = ? AND usage_date = ?",
            (user_key, today),
        ).fetchone()
        used = int(row["request_count"]) if row else 0
        if used >= limit:
            return {"allowed": False, "date": today, "used": used, "limit": limit, "remaining": 0}
        new_used = used + 1
        conn.execute(
            """
            INSERT INTO ai_usage (user_key, usage_date, request_count, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_key, usage_date) DO UPDATE SET
                request_count = excluded.request_count,
                updated_at = excluded.updated_at
            """,
            (user_key, today, new_used, now),
        )
        conn.commit()
    return {"allowed": True, "date": today, "used": new_used, "limit": limit, "remaining": max(0, limit - new_used)}


# --- Persistent AI Chat History ---
def list_chat_messages(user_id: str = "default", limit: int = 40) -> List[Dict[str, Any]]:
    with _get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, role, text, provider, created_at
            FROM chat_messages
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (user_id, limit),
        ).fetchall()
    return [dict(r) for r in reversed(rows)]


def save_chat_message(user_id: str, role: str, text: str, provider: str = "") -> Dict[str, Any]:
    now = datetime.now().isoformat(timespec="seconds")
    with _get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO chat_messages (user_id, role, text, provider, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, role, text, provider, now),
        )
        msg_id = cur.lastrowid
        conn.commit()
    return {"id": msg_id, "role": role, "text": text, "provider": provider, "created_at": now}


def clear_chat_messages(user_id: str = "default") -> None:
    with _get_connection() as conn:
        conn.execute("DELETE FROM chat_messages WHERE user_id = ?", (user_id,))
        conn.commit()
