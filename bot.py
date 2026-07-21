import asyncio
import logging
from datetime import datetime
from openpyxl import Workbook
from aiogram.types import BufferedInputFile
import io

from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from sqlalchemy import select

from states.states import CreateEvent, BroadcastMessage, EditEvent, AdminBan
from database.engine import engine, async_session
from database.models import Base, User, Event, EventParticipant, ActivityLog
from config import ADMIN_IDS

from aiogram.types import ReplyKeyboardMarkup, KeyboardButton

BOT_TOKEN = "enter your bot token here"

logging.basicConfig(level=logging.INFO)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

async def log_action(user_id: int, action: str, details: str = None):
    async with async_session() as session:
        log_entry = ActivityLog(user_id=user_id, action=action, details=details)
        session.add(log_entry)
        await session.commit()

def get_main_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📅 Мои мероприятия"), KeyboardButton(text="📋 Список мероприятий")],
            [KeyboardButton(text="➕ Создать мероприятие")],
        ],
        resize_keyboard=True
    )

@dp.message(CommandStart(deep_link=True))
async def cmd_start_deep_link(message: types.Message, command: CommandObject):
    async with async_session() as session:
        result = await session.execute(
            select(User).where(User.telegram_id == message.from_user.id)
        )
        user = result.scalar_one_or_none()

        if user is None:
            user = User(
                telegram_id=message.from_user.id,
                username=message.from_user.username,
                full_name=message.from_user.full_name,
            )
            session.add(user)
            await session.commit()
            await session.refresh(user)

        payload = command.args

        if payload and payload.startswith("event_"):
            event_id = int(payload.split("_")[1])
            result = await session.execute(select(Event).where(Event.id == event_id))
            event = result.scalar_one_or_none()

            if event is None:
                await message.answer("Мероприятие не найдено.", reply_markup=get_main_keyboard())
                return

            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="Записаться ✅", callback_data=f"join_{event.id}")]
            ])
            text = (
                f"Тебя пригласили на приватное мероприятие:\n\n"
                f"📌 <b>{event.title}</b>\n"
                f"{event.description}\n\n"
                f"📍 Место: {event.place}\n"
                f"🗓 Дата: {event.event_date.strftime('%d.%m.%Y %H:%M')}\n"
                f"👥 Макс. участников: {event.max_participants}"
            )
            await message.answer(text, reply_markup=keyboard, parse_mode="HTML")
            return

    await message.answer("Привет! Добро пожаловать в EventHub 🎉", reply_markup=get_main_keyboard())


@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    async with async_session() as session:
        result = await session.execute(
            select(User).where(User.telegram_id == message.from_user.id)
        )
        user = result.scalar_one_or_none()

        if user is None:
            user = User(
                telegram_id=message.from_user.id,
                username=message.from_user.username,
                full_name=message.from_user.full_name,
            )
            session.add(user)
            await session.commit()
            await session.refresh(user)
            await log_action(user.id, "user_registered", message.from_user.full_name)
            await message.answer(
                f"Привет, {message.from_user.first_name}! Ты зарегистрирован в EventHub 🎉",
                reply_markup=get_main_keyboard()
            )

        else:
            await message.answer(
                f"С возвращением, {message.from_user.first_name}! 👋",
                reply_markup=get_main_keyboard()
            )

@dp.message(Command("create_event"))
async def cmd_create_event(message: types.Message, state: FSMContext):
    async with async_session() as session:
        result = await session.execute(select(User).where(User.telegram_id == message.from_user.id))
        user = result.scalar_one_or_none()

        if user and user.is_banned:
            await message.answer("Ты заблокирован и не можешь создавать мероприятия.")
            return

    await state.set_state(CreateEvent.waiting_for_title)
    await message.answer("Введи название мероприятия:")


@dp.message(CreateEvent.waiting_for_title)
async def process_title(message: types.Message, state: FSMContext):
    await state.update_data(title=message.text)
    await state.set_state(CreateEvent.waiting_for_description)
    await message.answer("Теперь введи описание мероприятия:")


@dp.message(CreateEvent.waiting_for_description)
async def process_description(message: types.Message, state: FSMContext):
    await state.update_data(description=message.text)
    await state.set_state(CreateEvent.waiting_for_place)
    await message.answer("Укажи место проведения:")


@dp.message(CreateEvent.waiting_for_place)
async def process_place(message: types.Message, state: FSMContext):
    await state.update_data(place=message.text)
    await state.set_state(CreateEvent.waiting_for_date)
    await message.answer("Укажи дату и время (формат: ДД.ММ.ГГГГ ЧЧ:ММ, например 25.12.2026 18:00):")


@dp.message(CreateEvent.waiting_for_date)
async def process_date(message: types.Message, state: FSMContext):
    await state.update_data(event_date=message.text)
    await state.set_state(CreateEvent.waiting_for_max_participants)
    await message.answer("Укажи максимальное число участников (просто число):")


@dp.message(CreateEvent.waiting_for_max_participants)
async def process_max_participants(message: types.Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("Нужно ввести именно число. Попробуй ещё раз:")
        return

    try:
        event_date = datetime.strptime((await state.get_data())["event_date"], "%d.%m.%Y %H:%M")
    except ValueError:
        await message.answer(
            "Неверный формат даты. Введи в формате ДД.ММ.ГГГГ ЧЧ:ММ (например 25.12.2026 18:00). "
            "Попробуй ещё раз указать дату:"
        )
        await state.set_state(CreateEvent.waiting_for_date)
        return

    await state.update_data(max_participants=int(message.text))
    await state.set_state(CreateEvent.waiting_for_privacy)

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Публичное (видно всем)", callback_data="privacy_public")],
        [InlineKeyboardButton(text="Приватное (только по ссылке)", callback_data="privacy_private")],
    ])
    await message.answer("Какой тип мероприятия?", reply_markup=keyboard)


@dp.callback_query(CreateEvent.waiting_for_privacy, F.data.startswith("privacy_"))
async def process_privacy_choice(callback: types.CallbackQuery, state: FSMContext):
    is_private = callback.data == "privacy_private"
    data = await state.get_data()
    event_date = datetime.strptime(data["event_date"], "%d.%m.%Y %H:%M")

    async with async_session() as session:
        result = await session.execute(
            select(User).where(User.telegram_id == callback.from_user.id)
        )
        organizer = result.scalar_one_or_none()

        new_event = Event(
            title=data["title"],
            description=data["description"],
            place=data["place"],
            event_date=event_date,
            max_participants=data["max_participants"],
            organizer_id=organizer.id,
            is_private=is_private,
        )
        session.add(new_event)
        await session.commit()
        await session.refresh(new_event)
        await log_action(organizer.id, "event_created", new_event.title)

    bot_info = await bot.get_me()
    text = (
        f"Мероприятие «{data['title']}» создано! 🎉\n"
        f"Место: {data['place']}\n"
        f"Дата: {event_date.strftime('%d.%m.%Y %H:%M')}\n"
        f"Максимум участников: {data['max_participants']}\n"
        f"Тип: {'приватное 🔒' if is_private else 'публичное 🌐'}"
    )

    invite_link = f"https://t.me/{bot_info.username}?start=event_{new_event.id}"
    text += f"\n\nСсылка-приглашение:\n{invite_link}"

    await callback.message.answer(text)
    await state.clear()
    await callback.answer()


@dp.message(Command("events"))
async def cmd_list_events(message: types.Message):
    async with async_session() as session:
        result = await session.execute(
            select(Event).where(
                Event.is_registration_open == True,
                Event.is_private == False,
            )
        )
        events = result.scalars().all()

    if not events:
        await message.answer("Пока нет доступных мероприятий.")
        return

    for event in events:
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Записаться ✅", callback_data=f"join_{event.id}")]
        ])
        text = (
            f"📌 <b>{event.title}</b>\n"
            f"{event.description}\n\n"
            f"📍 Место: {event.place}\n"
            f"🗓 Дата: {event.event_date.strftime('%d.%m.%Y %H:%M')}\n"
            f"👥 Макс. участников: {event.max_participants}"
        )
        await message.answer(text, reply_markup=keyboard, parse_mode="HTML")


@dp.callback_query(F.data.startswith("join_"))
async def process_join_event(callback: types.CallbackQuery):
    event_id = int(callback.data.split("_")[1])

    async with async_session() as session:
        result = await session.execute(select(User).where(User.telegram_id == callback.from_user.id))
        user = result.scalar_one_or_none()

        if user and user.is_banned:
            await callback.answer("Ты заблокирован и не можешь записываться на мероприятия.", show_alert=True)
            return

        result = await session.execute(select(Event).where(Event.id == event_id))
        event = result.scalar_one_or_none()

        if event is None or not event.is_registration_open:
            await callback.answer("Регистрация на это мероприятие закрыта.", show_alert=True)
            return

        existing = await session.execute(
            select(EventParticipant).where(
                EventParticipant.event_id == event_id,
                EventParticipant.user_id == user.id,
            )
        )
        if existing.scalar_one_or_none():
            await callback.answer("Ты уже записан на это мероприятие!", show_alert=True)
            return

        count_result = await session.execute(
            select(EventParticipant).where(EventParticipant.event_id == event_id)
        )
        current_count = len(count_result.scalars().all())

        if event.max_participants and current_count >= event.max_participants:
            await callback.answer("Мест больше нет 😔", show_alert=True)
            return

        participant = EventParticipant(event_id=event_id, user_id=user.id)
        session.add(participant)
        await session.commit()
        await log_action(user.id, "user_joined_event", event.title)

    await callback.answer("Ты записан! ✅", show_alert=True)

@dp.message(Command("my_events"))
async def cmd_my_events(message: types.Message):
    async with async_session() as session:
        result = await session.execute(
            select(User).where(User.telegram_id == message.from_user.id)
        )
        user = result.scalar_one_or_none()

        if user is None:
            await message.answer("Сначала напиши /start, чтобы зарегистрироваться.")
            return

        result = await session.execute(select(Event).where(Event.organizer_id == user.id))
        organized_events = result.scalars().all()

        result = await session.execute(
            select(Event)
            .join(EventParticipant, EventParticipant.event_id == Event.id)
            .where(EventParticipant.user_id == user.id)
        )
        joined_events = result.scalars().all()

    all_events = {event.id: event for event in organized_events + joined_events}

    if not all_events:
        await message.answer("У тебя пока нет мероприятий — ни организованных, ни тех, куда ты записан.")
        return

    for event in all_events.values():
        is_organizer = event.organizer_id == user.id
        role = "👑 Организатор" if is_organizer else "🙋 Участник"

        buttons = [
            [InlineKeyboardButton(text="Список участников 👥", callback_data=f"participants_{event.id}")],
            [InlineKeyboardButton(text="Получить ссылку 🔗", callback_data=f"get_link_{event.id}")]
        ]
        if not is_organizer:
            buttons.append(
                [InlineKeyboardButton(text="Покинуть мероприятие ❌", callback_data=f"leave_{event.id}")]
            )
        else:
            reg_button_text = "Закрыть регистрацию 🔒" if event.is_registration_open else "Открыть регистрацию 🔓"
            buttons.append(
                [InlineKeyboardButton(text=reg_button_text, callback_data=f"toggle_reg_{event.id}")]
            )

            buttons.append(
                [InlineKeyboardButton(text="Написать участникам 📢", callback_data=f"broadcast_{event.id}")]
            )

            buttons.append(
                [InlineKeyboardButton(text="Изменить информацию ✏️", callback_data=f"edit_{event.id}")]
            )

            buttons.append(
                [InlineKeyboardButton(text="Выгрузить в Excel 📊", callback_data=f"export_{event.id}")]
            )

            buttons.append(
                [InlineKeyboardButton(text="Удалить мероприятие 🗑", callback_data=f"delete_event_{event.id}")]
            )

        keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)
        text = (
            f"📌 <b>{event.title}</b>\n"
            f"Роль: {role}\n"
            f"🗓 {event.event_date.strftime('%d.%m.%Y %H:%M')}"
        )
        await message.answer(text, reply_markup=keyboard, parse_mode="HTML")

@dp.message(F.text == "📅 Мои мероприятия")
async def button_my_events(message: types.Message):
    await cmd_my_events(message)


@dp.message(F.text == "📋 Список мероприятий")
async def button_list_events(message: types.Message):
    await cmd_list_events(message)


@dp.message(F.text == "➕ Создать мероприятие")
async def button_create_event(message: types.Message, state: FSMContext):
    await cmd_create_event(message, state)

@dp.callback_query(F.data.startswith("participants_"))
async def process_show_participants(callback: types.CallbackQuery):
    event_id = int(callback.data.split("_")[1])

    async with async_session() as session:
        result = await session.execute(select(Event).where(Event.id == event_id))
        event = result.scalar_one_or_none()

        result = await session.execute(
            select(User)
            .join(EventParticipant, EventParticipant.user_id == User.id)
            .where(EventParticipant.event_id == event_id)
        )
        participants = result.scalars().all()

    if not participants:
        await callback.message.answer(f"На мероприятие «{event.title}» пока никто не записался.")
    else:
        names = "\n".join(f"• {p.full_name} (@{p.username})" if p.username else f"• {p.full_name}" for p in participants)
        await callback.message.answer(f"👥 Участники «{event.title}»:\n\n{names}")

    await callback.answer()

@dp.callback_query(F.data.startswith("get_link_"))
async def process_get_link(callback: types.CallbackQuery):
    event_id = int(callback.data.split("_")[2])
    bot_info = await bot.get_me()
    invite_link = f"https://t.me/{bot_info.username}?start=event_{event_id}"
    await callback.message.answer(f"Ссылка на мероприятие:\n{invite_link}")
    await callback.answer()

@dp.callback_query(F.data.startswith("leave_"))
async def process_leave_event(callback: types.CallbackQuery):
    event_id = int(callback.data.split("_")[1])

    async with async_session() as session:
        result = await session.execute(
            select(User).where(User.telegram_id == callback.from_user.id)
        )
        user = result.scalar_one_or_none()

        result = await session.execute(
            select(EventParticipant).where(
                EventParticipant.event_id == event_id,
                EventParticipant.user_id == user.id,
            )
        )
        participant = result.scalar_one_or_none()

        if participant is None:
            await callback.answer("Ты не записан на это мероприятие.", show_alert=True)
            return

        await session.delete(participant)
        await session.commit()

    await callback.answer("Ты покинул мероприятие.", show_alert=True)
    await callback.message.edit_text(callback.message.text + "\n\n❌ Ты покинул это мероприятие.")

@dp.callback_query(F.data.startswith("toggle_reg_"))
async def process_toggle_registration(callback: types.CallbackQuery):
    event_id = int(callback.data.split("_")[2])

    async with async_session() as session:
        result = await session.execute(select(Event).where(Event.id == event_id))
        event = result.scalar_one_or_none()

        if event is None:
            await callback.answer("Мероприятие не найдено.", show_alert=True)
            return

        event.is_registration_open = not event.is_registration_open
        new_status = event.is_registration_open
        await session.commit()

    if new_status:
        await callback.answer("Регистрация снова открыта.", show_alert=True)
        await callback.message.edit_text(callback.message.text + "\n\n🔓 Регистрация открыта.")
    else:
        await callback.answer("Регистрация закрыта.", show_alert=True)
        await callback.message.edit_text(callback.message.text + "\n\n🔒 Регистрация закрыта.")
        
@dp.callback_query(F.data.startswith("delete_event_"))
async def process_delete_event(callback: types.CallbackQuery):
    event_id = int(callback.data.split("_")[2])

    async with async_session() as session:
        result = await session.execute(select(Event).where(Event.id == event_id))
        event = result.scalar_one_or_none()

        if event is None:
            await callback.answer("Мероприятие не найдено.", show_alert=True)
            return

        result = await session.execute(
            select(EventParticipant).where(EventParticipant.event_id == event_id)
        )
        participants = result.scalars().all()
        for participant in participants:
            await session.delete(participant)

        await session.delete(event)
        await session.commit()

    await callback.answer("Мероприятие удалено.", show_alert=True)
    await callback.message.edit_text(callback.message.text + "\n\n🗑 Мероприятие удалено.")

@dp.callback_query(F.data.startswith("broadcast_"))
async def process_start_broadcast(callback: types.CallbackQuery, state: FSMContext):
    event_id = int(callback.data.split("_")[1])

    await state.update_data(broadcast_event_id=event_id)
    await state.set_state(BroadcastMessage.waiting_for_message)

    await callback.message.answer("Введи текст сообщения, которое хочешь отправить всем участникам:")
    await callback.answer()

@dp.message(BroadcastMessage.waiting_for_message)
async def process_broadcast_message(message: types.Message, state: FSMContext):
    data = await state.get_data()
    event_id = data["broadcast_event_id"]

    async with async_session() as session:
        result = await session.execute(select(Event).where(Event.id == event_id))
        event = result.scalar_one_or_none()

        result = await session.execute(
            select(User)
            .join(EventParticipant, EventParticipant.user_id == User.id)
            .where(EventParticipant.event_id == event_id)
        )
        participants = result.scalars().all()

    if not participants:
        await message.answer("На это мероприятие пока никто не записан — рассылать некому.")
        await state.clear()
        return

    sent_count = 0
    failed_count = 0

    for participant in participants:
        try:
            await bot.send_message(
                chat_id=participant.telegram_id,
                text=f"📢 Сообщение от организатора «{event.title}»:\n\n{message.text}"
            )
            sent_count += 1
        except Exception:
            failed_count += 1

    await message.answer(
        f"Рассылка завершена ✅\nДоставлено: {sent_count}\nНе удалось доставить: {failed_count}"
    )
    await state.clear()

from aiogram.types import BotCommand


async def set_bot_commands():
    commands = [
        BotCommand(command="start", description="Начать работу с ботом"),
        BotCommand(command="create_event", description="Создать мероприятие"),
        BotCommand(command="events", description="Список доступных мероприятий"),
        BotCommand(command="my_events", description="Мои мероприятия"),
    ]
    await bot.set_my_commands(commands)

@dp.callback_query(F.data.startswith("edit_"))
async def process_start_edit(callback: types.CallbackQuery, state: FSMContext):
    event_id = int(callback.data.split("_")[1])
    await state.update_data(edit_event_id=event_id)
    await state.set_state(EditEvent.choosing_field)

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Название", callback_data="field_title")],
        [InlineKeyboardButton(text="Описание", callback_data="field_description")],
        [InlineKeyboardButton(text="Место", callback_data="field_place")],
        [InlineKeyboardButton(text="Дата", callback_data="field_event_date")],
        [InlineKeyboardButton(text="Макс. участников", callback_data="field_max_participants")],
    ])
    await callback.message.answer("Что хочешь изменить?", reply_markup=keyboard)
    await callback.answer()


@dp.callback_query(EditEvent.choosing_field, F.data.startswith("field_"))
async def process_choose_field(callback: types.CallbackQuery, state: FSMContext):
    field = callback.data.split("_", 1)[1]
    await state.update_data(edit_field=field)
    await state.set_state(EditEvent.waiting_for_new_value)

    field_names = {
        "title": "название",
        "description": "описание",
        "place": "место",
        "event_date": "дату (формат ДД.ММ.ГГГГ ЧЧ:ММ)",
        "max_participants": "максимальное число участников (число)",
    }
    await callback.message.answer(f"Введи новое значение для поля «{field_names[field]}»:")
    await callback.answer()

@dp.message(EditEvent.waiting_for_new_value)
async def process_new_value(message: types.Message, state: FSMContext):
    data = await state.get_data()
    event_id = data["edit_event_id"]
    field = data["edit_field"]

    new_value = message.text

    if field == "max_participants":
        if not new_value.isdigit():
            await message.answer("Нужно ввести число. Попробуй ещё раз:")
            return
        new_value = int(new_value)

    if field == "event_date":
        try:
            new_value = datetime.strptime(new_value, "%d.%m.%Y %H:%M")
        except ValueError:
            await message.answer("Неверный формат даты. Введи в формате ДД.ММ.ГГГГ ЧЧ:ММ. Попробуй ещё раз:")
            return

    field_names_ru = {
        "title": "название",
        "description": "описание",
        "place": "место проведения",
        "event_date": "дату",
        "max_participants": "максимальное число участников",
    }

    async with async_session() as session:
        result = await session.execute(select(Event).where(Event.id == event_id))
        event = result.scalar_one_or_none()

        if event is None:
            await message.answer("Мероприятие не найдено.")
            await state.clear()
            return

        setattr(event, field, new_value)
        await session.commit()

        result = await session.execute(
            select(User)
            .join(EventParticipant, EventParticipant.user_id == User.id)
            .where(EventParticipant.event_id == event_id)
        )
        participants = result.scalars().all()

        display_value = new_value.strftime('%d.%m.%Y %H:%M') if field == "event_date" else new_value

    await message.answer("Информация обновлена ✅")

    for participant in participants:
        try:
            await bot.send_message(
                chat_id=participant.telegram_id,
                text=(
                    f"🔔 Изменения в мероприятии «{event.title}»:\n"
                    f"Изменено поле «{field_names_ru[field]}» на: {display_value}"
                )
            )
        except Exception:
            pass

    await state.clear()

def is_admin(telegram_id: int) -> bool:
    return telegram_id in ADMIN_IDS


@dp.message(Command("admin"))
async def cmd_admin_panel(message: types.Message):
    if not is_admin(message.from_user.id):
        await message.answer("У тебя нет доступа к этой команде.")
        return

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 Статистика", callback_data="admin_stats")],
        [InlineKeyboardButton(text="📋 Все мероприятия", callback_data="admin_all_events")],
        [InlineKeyboardButton(text="🚫 Забанить пользователя", callback_data="admin_ban_prompt")],
        [InlineKeyboardButton(text="📜 Последние логи", callback_data="admin_logs")],
    ])
    await message.answer("Панель администратора:", reply_markup=keyboard)

@dp.callback_query(F.data == "admin_stats")
async def process_admin_stats(callback: types.CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    async with async_session() as session:
        users_count = len((await session.execute(select(User))).scalars().all())
        events_count = len((await session.execute(select(Event))).scalars().all())
        active_events = len(
            (await session.execute(select(Event).where(Event.is_registration_open == True))).scalars().all()
        )
        participants_count = len((await session.execute(select(EventParticipant))).scalars().all())

    text = (
        f"📊 Статистика бота:\n\n"
        f"👤 Пользователей: {users_count}\n"
        f"📌 Всего мероприятий: {events_count}\n"
        f"🟢 Активных (открыта регистрация): {active_events}\n"
        f"🙋 Всего записей на мероприятия: {participants_count}"
    )
    await callback.message.answer(text)
    await callback.answer()

@dp.callback_query(F.data == "admin_logs")
async def process_admin_logs(callback: types.CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    async with async_session() as session:
        result = await session.execute(
            select(ActivityLog).order_by(ActivityLog.created_at.desc()).limit(20)
        )
        logs = result.scalars().all()

    if not logs:
        await callback.message.answer("Логов пока нет.")
        await callback.answer()
        return

    lines = []
    for log in logs:
        time_str = log.created_at.strftime('%d.%m %H:%M')
        line = f"{time_str} | {log.action}"
        if log.details:
            line += f" | {log.details}"
        lines.append(line)

    text = "📜 Последние 20 действий:\n\n" + "\n".join(lines)
    await callback.message.answer(text)
    await callback.answer()

@dp.callback_query(F.data == "admin_all_events")
async def process_admin_all_events(callback: types.CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    async with async_session() as session:
        result = await session.execute(select(Event))
        events = result.scalars().all()

    if not events:
        await callback.message.answer("Мероприятий пока нет.")
        await callback.answer()
        return

    for event in events:
        privacy = "🔒 приватное" if event.is_private else "🌐 публичное"
        status = "открыта" if event.is_registration_open else "закрыта"
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Удалить 🗑", callback_data=f"admin_delete_{event.id}")]
        ])
        text = (
            f"📌 <b>{event.title}</b> ({privacy})\n"
            f"Организатор ID: {event.organizer_id}\n"
            f"Регистрация: {status}\n"
            f"🗓 {event.event_date.strftime('%d.%m.%Y %H:%M')}"
        )
        await callback.message.answer(text, reply_markup=keyboard, parse_mode="HTML")

    await callback.answer()

@dp.callback_query(F.data.startswith("admin_delete_"))
async def process_admin_delete_event(callback: types.CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    event_id = int(callback.data.split("_")[2])

    async with async_session() as session:
        result = await session.execute(select(Event).where(Event.id == event_id))
        event = result.scalar_one_or_none()

        if event is None:
            await callback.answer("Мероприятие не найдено.", show_alert=True)
            return

        result = await session.execute(
            select(EventParticipant).where(EventParticipant.event_id == event_id)
        )
        for participant in result.scalars().all():
            await session.delete(participant)

        await session.delete(event)
        await session.commit()

    await callback.answer("Мероприятие удалено администратором.", show_alert=True)
    await callback.message.edit_text(callback.message.text + "\n\n🗑 Удалено администратором.")

@dp.callback_query(F.data == "admin_ban_prompt")
async def process_admin_ban_prompt(callback: types.CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("Нет доступа.", show_alert=True)
        return

    await state.set_state(AdminBan.waiting_for_user_id)
    await callback.message.answer(
        "Введи Telegram ID пользователя, которого нужно забанить.\n"
        "(Узнать ID можно, например, через @userinfobot)"
    )
    await callback.answer()


@dp.message(AdminBan.waiting_for_user_id)
async def process_admin_ban_execute(message: types.Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await state.clear()
        return

    if not message.text.isdigit():
        await message.answer("Нужно ввести числовой ID. Попробуй ещё раз:")
        return

    target_telegram_id = int(message.text)

    async with async_session() as session:
        result = await session.execute(select(User).where(User.telegram_id == target_telegram_id))
        user = result.scalar_one_or_none()

        if user is None:
            await message.answer("Пользователь с таким ID не найден в базе бота.")
            await state.clear()
            return

        user.is_banned = True
        await session.commit()
        await log_action(user.id, "user_banned", f"Забанен админом {message.from_user.id}")

    await message.answer(f"Пользователь {target_telegram_id} забанен ✅")
    await state.clear()

@dp.callback_query(F.data.startswith("export_"))
async def process_export_excel(callback: types.CallbackQuery):
    event_id = int(callback.data.split("_")[1])

    async with async_session() as session:
        result = await session.execute(select(Event).where(Event.id == event_id))
        event = result.scalar_one_or_none()

        if event is None:
            await callback.answer("Мероприятие не найдено.", show_alert=True)
            return

        result = await session.execute(
            select(User)
            .join(EventParticipant, EventParticipant.user_id == User.id)
            .where(EventParticipant.event_id == event_id)
        )
        participants = result.scalars().all()

    if not participants:
        await callback.answer("Пока никто не записался — нечего выгружать.", show_alert=True)
        return

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Участники"

    sheet.append(["№", "ФИО", "Username", "Telegram ID"])

    for index, participant in enumerate(participants, start=1):
        sheet.append([
            index,
            participant.full_name,
            f"@{participant.username}" if participant.username else "—",
            participant.telegram_id,
        ])

    buffer = io.BytesIO()
    workbook.save(buffer)
    buffer.seek(0)

    file = BufferedInputFile(buffer.read(), filename=f"{event.title}_participants.xlsx")
    await callback.message.answer_document(file, caption=f"Список участников «{event.title}»")
    await callback.answer()

async def create_tables():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def main():
    await create_tables()
    print("Таблицы созданы (или уже были созданы) ✅")
    await set_bot_commands()
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())