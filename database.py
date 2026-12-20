import json
import os
import shutil
import logging
from typing import Dict, Optional, Tuple

logger = logging.getLogger(__name__)

DB_FILE = "santa_db.json"
DB_BACKUP = "santa_db_backup.json"

def load_db() -> Dict:
    try:
        if os.path.exists(DB_FILE):
            with open(DB_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if "participants" not in data:
                    raise ValueError("Повреждённая структура БД")
                return data
    except (json.JSONDecodeError, ValueError) as e:
        logger.error(f"БД повреждена: {e}. Восстанавливаю из бэкапа.")
        if os.path.exists(DB_BACKUP):
            try:
                with open(DB_BACKUP, "r", encoding="utf-8") as f:
                    return json.load(f)
            except:
                pass
    
    logger.warning("Создаю новую пустую БД")
    return {"participants": {}, "assignments": {}, "gifts": {}, "drawn": False}

def save_db(db: Dict):
    if os.path.exists(DB_FILE):
        try:
            shutil.copy2(DB_FILE, DB_BACKUP)
        except Exception as e:
            logger.error(f"Не удалось создать бэкап: {e}")
    
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)

def is_registered(user_id: int) -> bool:
    return str(user_id) in load_db()["participants"]

def add_participant(user_id: int, name: str, wishlist: str) -> Tuple[bool, str]:
    if is_registered(user_id):
        return False, "❌ Ты уже зарегистрирован!"
    if not name.strip() or not wishlist.strip():
        return False, "❌ Имя и вишлист не могут быть пустыми!"
        
    db = load_db()
    db["participants"][str(user_id)] = {
        "name": name.strip(),
        "wishlist": wishlist.strip(),
        "assigned_to": None,
        "gift_sent": False,
        "gift_confirmed": False
    }
    save_db(db)
    return True, f"✅ Ты зарегистрирован, {name}!"

def get_participants() -> Dict:
    return load_db()["participants"]

def get_participant(user_id: int) -> Optional[Dict]:
    return load_db()["participants"].get(str(user_id))

def is_drawn() -> bool:
    return load_db().get("drawn", False)

def assign_santas() -> Tuple[bool, str]:
    db = load_db()
    if db.get("drawn"):
        return False, "⚠️ Жеребьёвка уже проведена! Сначала сбрось её."
    
    participants = list(db["participants"].keys())
    if len(participants) < 3:
        return False, f"❌ Нужно минимум 3 участника! Сейчас: {len(participants)}"
    
    no_wishlist = [db["participants"][uid]["name"] for uid in participants if not db["participants"][uid].get("wishlist")]
    if no_wishlist:
        return False, "❌ У этих нет вишлиста:\n" + "\n".join(f"• {n}" for n in no_wishlist)
    
    import random
    # Алгоритм Деранжементов (гарантированно без совпадений)
    for _ in range(1000):
        receivers = participants.copy()
        random.shuffle(receivers)
        if all(g != r for g, r in zip(participants, receivers)):
            break
    else:
        return False, "❌ Ошибка жеребьёвки (не удалось найти комбинацию)."
    
    for i, giver in enumerate(participants):
        db["participants"][giver]["assigned_to"] = receivers[i]
        db["participants"][giver]["gift_sent"] = False
        db["participants"][giver]["gift_confirmed"] = False
        
    db["assignments"] = {g: r for g, r in zip(participants, receivers)}
    db["gifts"] = {}
    db["drawn"] = True
    save_db(db)
    return True, f"✅ Жеребьёвка проведена! ({len(participants)} чел.)"

def reset_draw():
    db = load_db()
    for uid in db["participants"]:
        db["participants"][uid]["assigned_to"] = None
        db["participants"][uid]["gift_sent"] = False
        db["participants"][uid]["gift_confirmed"] = False
    db["assignments"] = {}
    db["gifts"] = {}
    db["drawn"] = False
    save_db(db)

def get_assignment(user_id: int) -> Optional[str]:
    return load_db()["participants"].get(str(user_id), {}).get("assigned_to")

def save_gift(giver_id: int, receiver_id: int, qr_file_id: str, address: str) -> bool:
    if not address.strip():
        return False
    db = load_db()
    db["gifts"][str(giver_id)] = {
        "receiver_id": str(receiver_id),
        "qr_file_id": qr_file_id,
        "address": address.strip()
    }
    db["participants"][str(giver_id)]["gift_sent"] = True
    save_db(db)
    return True

def get_gift_for_receiver(receiver_id: int) -> Optional[Dict]:
    db = load_db()
    for giver_id, gift in db["gifts"].items():
        if gift["receiver_id"] == str(receiver_id):
            return {"giver_id": giver_id, **gift}
    return None

def confirm_gift(receiver_id: int) -> Tuple[bool, Optional[int]]:
    db = load_db()
    if db["participants"].get(str(receiver_id), {}).get("gift_confirmed"):
        return False, None
    
    giver_id = None
    for gift in db["gifts"].values():
        if gift["receiver_id"] == str(receiver_id):
            giver_id = int(gift["giver_id"])
            break
            
    if giver_id:
        db["participants"][str(receiver_id)]["gift_confirmed"] = True
        save_db(db)
        return True, giver_id
    return False, None

def get_admin_stats() -> str:
    db = load_db()
    p = db["participants"]
    total = len(p)
    sent = sum(1 for x in p.values() if x.get("gift_sent"))
    confirmed = sum(1 for x in p.values() if x.get("gift_confirmed"))
    drawn = "✅ Да" if db.get("drawn") else "❌ Нет"
    return f"📊 *Статистика:*\n👥 Всего: {total}\n📤 Отправили: {sent}\n✅ Забрали: {confirmed}\n🎲 Жеребьёвка: {drawn}"

def get_participant_list() -> str:
    db = load_db()
    p = db["participants"]
    if not p:
        return "📋 Список пуст"
    lines = ["👥 *Участники:*"]
    for uid, data in p.items():
        sent = "📤" if data.get("gift_sent") else "⏳"
        confirmed = "✅" if data.get("gift_confirmed") else "❌"
        lines.append(f"• {data['name']} — Отпр: {sent}, Забрал: {confirmed}")
    return "\n".join(lines)