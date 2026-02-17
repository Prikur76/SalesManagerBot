import logging
import asyncio
import os
from environs import Env
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
from openai import OpenAI

# получим переменные окружения из .env
env = Env()
env.read_env()

# Настройка логирования
logging.basicConfig(level=logging.INFO)

# --- Настройки ---
TOKEN = env.str("TELEGRAM_TOKEN")
client = OpenAI(api_key=env.str("OPENAI_API_KEY"), base_url=env.str("OPENAI_BASE_URL"))

bot = Bot(token=TOKEN)
dp = Dispatcher()

# Временное хранилище (в памяти)
db = {"tasks": [], "deals": []}


# --- Состояния (FSM) ---
class TaskStates(StatesGroup):
    name = State()
    time = State()


class DealStates(StatesGroup):
    name = State()
    amount = State()
    status = State()
    change_status = State()


# --- Клавиатуры ---
def main_menu():
    kb = [
        [KeyboardButton(text="Добавить задачу"), KeyboardButton(text="Добавить сделку")],
        [KeyboardButton(text="Просмотреть задачи"), KeyboardButton(text="Просмотреть сделки")],
        [KeyboardButton(text="Получить мотивацию")]
    ]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True)


# --- Обработчики /start ---
@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    await message.answer(
        f"Привет, {message.from_user.full_name}! Я твой помощник по продажам и маркетингу. Выбери действие:",
        reply_markup=main_menu()
    )


# --- ЛОГИКА ЗАДАЧ ---
@dp.message(F.text == "Добавить задачу")
async def add_task(message: types.Message, state: FSMContext):
    await message.answer("Введите название задачи:")
    await state.set_state(TaskStates.name)


@dp.message(TaskStates.name)
async def task_name(message: types.Message, state: FSMContext):
    await state.update_data(name=message.text)
    await message.answer("Введите время выполнения задачи:")
    await state.set_state(TaskStates.time)


@dp.message(TaskStates.time)
async def task_time(message: types.Message, state: FSMContext):
    data = await state.get_data()
    db["tasks"].append({"id": len(db["tasks"]), "name": data['name'], "time": message.text})
    await message.answer(f"✅ Задача сохранена! Это твой шанс закрыть сделку!", reply_markup=main_menu())
    await state.clear()


@dp.message(F.text == "Просмотреть задачи")
async def show_tasks(message: types.Message):
    if not db["tasks"]:
        return await message.answer("Список задач пуст.")
    
    for task in db["tasks"]:
        inline_kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Удалить задачу", callback_data=f"del_task_{task['id']}")]
        ])
        await message.answer(f"📌 {task['name']}\n⏰ Время: {task['time']}", reply_markup=inline_kb)


@dp.callback_query(F.data.startswith("del_task_"))
async def delete_task(callback: types.CallbackQuery):
    task_id = int(callback.data.split("_")[2])
    db["tasks"] = [t for t in db["tasks"] if t["id"] != task_id]
    await callback.answer("Задача удалена")
    await callback.message.delete()


# --- ЛОГИКА СДЕЛОК ---
@dp.message(F.text == "Добавить сделку")
async def add_deal(message: types.Message, state: FSMContext):
    await message.answer("Введите название сделки:")
    await state.set_state(DealStates.name)


@dp.message(DealStates.name)
async def deal_name(message: types.Message, state: FSMContext):
    await state.update_data(name=message.text)
    await message.answer("Введите сумму сделки:")
    await state.set_state(DealStates.amount)


@dp.message(DealStates.amount)
async def deal_amount(message: types.Message, state: FSMContext):
    await state.update_data(amount=message.text)
    await message.answer("Введите статус сделки (например, 'В процессе'):")
    await state.set_state(DealStates.status)


@dp.message(DealStates.status)
async def deal_status(message: types.Message, state: FSMContext):
    data = await state.get_data()
    db["deals"].append({
        "id": len(db["deals"]), 
        "name": data['name'], 
        "amount": data['amount'], 
        "status": message.text
    })
    await message.answer("✅ Сделка успешно добавлена!", reply_markup=main_menu())
    await state.clear()


@dp.message(F.text == "Просмотреть сделки")
async def show_deals(message: types.Message):
    if not db["deals"]:
        return await message.answer("Сделок пока нет.")
    
    for deal in db["deals"]:
        inline_kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📝 Изменить статус", callback_data=f"edit_deal_{deal['id']}")]
        ])
        await message.answer(
            f"💰 Сделка: {deal['name']}\nСумма: {deal['amount']}\nСтатус: {deal['status']}", 
            reply_markup=inline_kb
        )


@dp.callback_query(F.data.startswith("edit_deal_"))
async def edit_deal_status_start(callback: types.CallbackQuery, state: FSMContext):
    deal_id = int(callback.data.split("_")[2])
    await state.update_data(edit_id=deal_id)
    await callback.message.answer("Введите новый статус для этой сделки:")
    await state.set_state(DealStates.change_status)
    await callback.answer()


@dp.message(DealStates.change_status)
async def edit_deal_status_finish(message: types.Message, state: FSMContext):
    data = await state.get_data()
    for deal in db["deals"]:
        if deal["id"] == data["edit_id"]:
            deal["status"] = message.text
            break
    await message.answer("✅ Статус обновлен!", reply_markup=main_menu())
    await state.clear()


# --- МОТИВАЦИЯ (OpenAI) ---
@dp.message(F.text == "Получить мотивацию")
async def get_motivation(message: types.Message):
    try:
        response = client.chat.completions.create(
            model=env.str("OPENAI_MODEL"),
            messages=[{"role": "user", "content": "Придумай одну короткую, мощную мотивирующую фразу для менеджера по продажам."}]
        )
        await message.answer(f"🔥 {response.choices[0].message.content}")
    except:
        await message.answer("Ты — лучший! Каждая сделка делает тебя сильнее! 💪")


# --- ЗАПУСК ---
async def main():
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())