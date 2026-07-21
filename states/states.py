try:
    from aiogram.fsm.state import State, StatesGroup
except ImportError:
    from aiogram.dispatcher.filters.state import State, StatesGroup


class CreateEvent(StatesGroup):
    waiting_for_title = State()
    waiting_for_description = State()
    waiting_for_place = State()
    waiting_for_date = State()
    waiting_for_max_participants = State()

class BroadcastMessage(StatesGroup):
    waiting_for_message = State()

class EditEvent(StatesGroup):
    choosing_field = State()
    waiting_for_new_value = State()

class CreateEvent(StatesGroup):
    waiting_for_title = State()
    waiting_for_description = State()
    waiting_for_place = State()
    waiting_for_date = State()
    waiting_for_max_participants = State()
    waiting_for_privacy = State()

class AdminBan(StatesGroup):
    waiting_for_user_id = State()