import os
import asyncio
import logging
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from config import BOT_TOKEN, ADMIN_ID, MIN_BUDGET
from database import (
    is_registered, add_participant, get_participants, get_participant,
    assign_santas, get_assignment, save_gift, get_gift_for_receiver,
    is_drawn, get_admin_stats, confirm_gift, reset_draw, get_participant_list
)

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
user_states = {}

# --- КЛАВИАТУРЫ ---
def cancel_btn():
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_action")]])

def main_menu(user_id: int = None):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📝 Регистрация", callback_data="reg")],
        [InlineKeyboardButton(text="🎁 Мой подопечный", callback_data="my_target")],
        [InlineKeyboardButton(text="📦 Мне прислали подарок", callback_data="my_gift")],
    ])
    if is_drawn(): 
        kb.inline_keyboard.append([InlineKeyboardButton(text="📤 Отправить QR и адрес", callback_data="send_gift")])
    if user_id == ADMIN_ID:
        kb.inline_keyboard.append([InlineKeyboardButton(text="👑 Админ-панель", callback_data="admin_panel")])
    return kb

def admin_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 Статистика", callback_data="admin_stats")],
        [InlineKeyboardButton(text="👥 Список участников", callback_data="admin_list")],
        [InlineKeyboardButton(text="🎲 Жеребьёвка", callback_data="admin_draw")],
        [InlineKeyboardButton(text="🔄 Сбросить жеребьёвку", callback_data="admin_reset")],
        [InlineKeyboardButton(text="◀️ Назад в меню", callback_data="back_to_main")],
    ])

# --- УТИЛИТЫ ---
def clear_state(user_id: int):
    keys_to_delete = [k for k in user_states.keys() if str(k) == str(user_id) or str(k).startswith(f"{user_id}_")]
    for k in keys_to_delete:
        del user_states[k]

# --- СТАРТ ---
@dp.message(Command("start"))
async def cmd_start(message: Message):
    user_id = message.from_user.id
    name = message.from_user.full_name
    clear_state(user_id) # Сброс при старте
    logger.info(f"Start: {user_id} ({name})")
    
    if is_registered(user_id):
        await message.answer(f"🎄 Привет, {name}! Ты уже в игре.", reply_markup=main_menu(user_id))
    else:
        await message.answer(
            f"🎄 *Привет, {name}!*\n\n"
            f"Я бот Тайного Санты 8 «О».\n"
            f"💰 Бюджет: от {MIN_BUDGET}₽\n\n"
            f"Нажми кнопку ниже, чтобы начать:",
            parse_mode="Markdown",
            reply_markup=main_menu(user_id)
        )

# --- РЕГИСТРАЦИЯ ---
@dp.callback_query(F.data == "reg")
async def cb_reg(callback: CallbackQuery):
    user_id = callback.from_user.id
    if is_registered(user_id):
        await callback.answer("Ты уже зарегистрирован!", show_alert=True)
        return
    
    clear_state(user_id)
    user_states[user_id] = "waiting_name"
    await callback.message.edit_text("✏️ *Как тебя зовут?*\n(Напиши имя или ник)", parse_mode="Markdown")
    await callback.answer()

@dp.message(F.text)
async def handle_text(message: Message):
    user_id = message.from_user.id
    state = user_states.get(user_id)
    
    if state == "waiting_name":
        if not message.text.strip():
            await message.answer("Имя не может быть пустым! Напиши ещё раз:")
            return
        user_states[user_id] = "waiting_wishlist"
        user_states[f"{user_id}_name"] = message.text
        await message.answer(f"Принято, {message.text}!\n\n📝 *Теперь напиши свой ВИШЛИСТ* (3-5 желаний):\n\n1. Вещь — цена\n2. Вещь — цена", parse_mode="Markdown")
        
    elif state == "waiting_wishlist":
        if not message.text.strip():
            await message.answer("Вишлист не может быть пустым! Напиши ещё раз:")
            return
        name = user_states.pop(f"{user_id}_name", message.from_user.full_name)
        success, msg = add_participant(user_id, name, message.text)
        clear_state(user_id)
        await message.answer(msg, reply_markup=main_menu(user_id))
        
    elif state == "waiting_address":
        if not message.text.strip():
            await message.answer("Адрес не может быть пустым! Напиши адрес ПВЗ:")
            return
            
        qr_file_id = user_states.get(f"{user_id}_qr")
        receiver_id = get_assignment(user_id)
        
        if receiver_id and qr_file_id:
            if save_gift(user_id, receiver_id, qr_file_id, message.text):
                try:
                    await bot.send_photo(
                        receiver_id, 
                        qr_file_id, 
                        caption=f"🎁 *Твой Тайный Санта отправил подарок!*\n\n📍 *Адрес получения (Озон/ВБ):*\n{message.text}\n\n👇 Когда заберешь, нажми кнопку ниже!", 
                        parse_mode="Markdown", 
                        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✅ Я забрал подарок!", callback_data="confirm_receipt")]])
                    )
                    await message.answer("🚀 Отлично! QR и адрес отправлены твоему подопечному.", reply_markup=main_menu(user_id))
                except Exception as e:
                    logger.error(f"Ошибка отправки фото: {e}")
                    await message.answer(f"❌ Ошибка отправки. Попробуй ещё раз.", reply_markup=main_menu(user_id))
            else:
                await message.answer("Ошибка сохранения адреса.")
        else:
            await message.answer("❌ Ошибка данных. Начни отправку заново.", reply_markup=main_menu(user_id))
            
        clear_state(user_id)
        
    else:
        # Если нет активного состояния, игнорируем обычный текст (команды обработаются отдельно)
        pass

@dp.message(F.photo)
async def handle_photo(message: Message):
    user_id = message.from_user.id
    if user_states.get(user_id) == "waiting_qr":
        file_id = message.photo[-1].file_id
        user_states[user_id] = "waiting_address"
        user_states[f"{user_id}_qr"] = file_id
        await message.answer("📍 *Теперь напиши адрес ПВЗ* (Озон или ВБ), куда дойти.", parse_mode="Markdown", reply_markup=cancel_btn())
    else:
        await message.answer("🤔 Я не жду фото сейчас. Используй меню.", reply_markup=main_menu(user_id))

# --- МОЙ ПОДОПЕЧНЫЙ ---
@dp.callback_query(F.data == "my_target")
async def cb_target(callback: CallbackQuery):
    user_id = callback.from_user.id
    clear_state(user_id) # Сброс состояния
    
    if not is_registered(user_id):
        await callback.answer("Сначала зарегистрируйся!", show_alert=True)
        return
    if not is_drawn():
        await callback.answer("Жеребьёвка еще не была!", show_alert=True)
        return
    
    receiver_id = get_assignment(user_id)
    receiver = get_participant(receiver_id)
    
    if not receiver:
        await callback.answer("❌ Ошибка: подопечный не найден", show_alert=True)
        return
    
    text = (
        f"🎅 *Твой подопечный:*\n"
        f"👤 *{receiver['name']}*\n\n"
        f"📝 *Его ВИШЛИСТ:*\n{receiver['wishlist']}\n\n"
        f"💡 *Если не знаешь, что дарить — загляни в вишлист выше!*\n"
        f"💰 Бюджет: от {MIN_BUDGET}₽"
    )
    
    await callback.message.edit_text(text, parse_mode="Markdown", reply_markup=main_menu(user_id))
    await callback.answer()

# --- ОТПРАВКА ПОДАРКА ---
@dp.callback_query(F.data == "send_gift")
async def cb_send(callback: CallbackQuery):
    user_id = callback.from_user.id
    clear_state(user_id)
    
    if not is_drawn():
        await callback.answer("Рано!", show_alert=True)
        return
    
    p = get_participant(user_id)
    if p.get("gift_sent"):
        await callback.answer("Ты уже отправил подарок!", show_alert=True)
        return
        
    user_states[user_id] = "waiting_qr"
    await callback.message.edit_text("📸 *Скинь фото QR-кода* (или штрихкода) для получения посылки.", parse_mode="Markdown", reply_markup=cancel_btn())
    await callback.answer()

# --- ОТМЕНА ДЕЙСТВИЯ ---
@dp.callback_query(F.data == "cancel_action")
async def cb_cancel(callback: CallbackQuery):
    user_id = callback.from_user.id
    clear_state(user_id)
    await callback.message.edit_text("Действие отменено.", reply_markup=main_menu(user_id))
    await callback.answer()

# --- МНЕ ПРИСЛАЛИ ПОДАРОК ---
@dp.callback_query(F.data == "my_gift")
async def cb_my_gift(callback: CallbackQuery):
    user_id = callback.from_user.id
    clear_state(user_id)
    
    if not is_registered(user_id):
        await callback.answer("Сначала зарегистрируйся!", show_alert=True)
        return

    gift = get_gift_for_receiver(user_id)
    
    if not gift:
        await callback.message.edit_text("📦 Пока никто не прислал тебе подарок. Жди!", reply_markup=main_menu(user_id))
        await callback.answer()
        return

    try:
        # Отправляем фото отдельным сообщением, чтобы не ломать верстку текущего
        await bot.send_photo(
            user_id,
            gift["qr_file_id"],
            caption=f"🎁 *Твой Тайный Санта отправил подарок!*\n\n📍 *Адрес получения (Озон/ВБ):*\n{gift['address']}\n\n👇 Когда заберешь, нажми кнопку ниже!",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="✅ Я забрал подарок!", callback_data="confirm_receipt")]])
        )
        await callback.message.edit_text("📬 Твой подарок показан выше! 👆", reply_markup=main_menu(user_id))
        await callback.answer()
    except Exception as e:
        logger.error(f"Ошибка отправки QR: {e}")
        await callback.answer("❌ Ошибка показа подарка", show_alert=True)

# --- ПОДТВЕРЖДЕНИЕ ПОЛУЧЕНИЯ ---
@dp.callback_query(F.data == "confirm_receipt")
async def cb_confirm(callback: CallbackQuery):
    user_id = callback.from_user.id
    clear_state(user_id)
    
    success, giver_id = confirm_gift(user_id)
    
    if success and giver_id:
        await callback.message.edit_text("🎉 Отлично! Поздравляем с подарком! 🥳", reply_markup=main_menu(user_id))
        await callback.answer()
        
        try:
            await bot.send_message(
                giver_id, 
                f"🎉 *Твой подопечный забрал подарок!*\n\nМиссия выполнена, Санта! ✨", 
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.error(f"Не удалось уведомить дарителя {giver_id}: {e}")
    else:
        await callback.answer("Ты уже подтверждал получение!", show_alert=True)

# --- АДМИН-ПАНЕЛЬ ---
@dp.callback_query(F.data == "admin_panel")
async def cb_admin_panel(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("⛔ Ты не админ!", show_alert=True)
        return
    clear_state(callback.from_user.id)
    await callback.message.edit_text("👑 *Админ-панель*\n\nВыбери действие:", parse_mode="Markdown", reply_markup=admin_menu())
    await callback.answer()

@dp.callback_query(F.data == "back_to_main")
async def cb_back(callback: CallbackQuery):
    clear_state(callback.from_user.id)
    await callback.message.edit_text("🎄 Главное меню:", reply_markup=main_menu(callback.from_user.id))
    await callback.answer()

@dp.callback_query(F.data.startswith("admin_"))
async def cb_admin(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("⛔ Ты не админ!", show_alert=True)
        return
        
    action = callback.data.split("_")[1]
    clear_state(callback.from_user.id)
    logger.info(f"Админ действие: {action}")
    
    try:
        if action == "stats":
            await callback.message.edit_text(get_admin_stats(), parse_mode="Markdown", reply_markup=admin_menu())
        elif action == "list":
            await callback.message.edit_text(get_participant_list(), parse_mode="Markdown", reply_markup=admin_menu())
        elif action == "draw":
            ok, msg = assign_santas()
            await callback.message.edit_text(msg, reply_markup=admin_menu())
            if ok:
                failed_users = []
                participants = get_participants()
                for uid in participants:
                    try: 
                        await bot.send_message(int(uid), "🎲 Жеребьёвка проведена! Жми 'Мой подопечный' в меню.", reply_markup=main_menu(int(uid)))
                    except Exception as e:
                        failed_users.append(uid)
                
                if failed_users:
                    logger.warning(f"Не удалось отправить уведомления пользователям: {failed_users}")
        elif action == "reset":
            reset_draw()
            await callback.message.edit_text("🔄 Жеребьёвка сброшена!", reply_markup=admin_menu())
    except Exception as e:
        logger.error(f"Ошибка в админке: {e}")
        await callback.answer(f"Ошибка: {e}", show_alert=True)
    
    await callback.answer()

async def health_check_server():
    """Мини-HTTP сервер для Render (health check)."""
    from aiohttp import web
    async def handle(request):
        return web.Response(text="Bot is alive 🎅")
    app = web.Application()
    app.router.add_get("/", handle)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.getenv("PORT", "8080"))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    logger.info(f"Health-check сервер на порту {port}")

async def main():
    import os
    logger.info("🎄 Бот Тайного Санты запускается...")
    # Запускаем health-check сервер параллельно с ботом
    asyncio.create_task(health_check_server())
    try:
        await dp.start_polling(bot)
    except Exception as e:
        logger.error(f"Критическая ошибка polling: {e}")

if __name__ == "__main__":
    asyncio.run(main())