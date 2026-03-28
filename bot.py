"""
bot.py — Personal Finance Telegram Bot
Reads all secrets from environment variables (set on Railway dashboard).
"""

import logging
import os
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (Application, CommandHandler, MessageHandler,
                           filters, ContextTypes, CallbackQueryHandler)
import pytz

from categories import CATEGORY_MAP, CATEGORIES_DISPLAY
import sheets_helper as sh

logging.basicConfig(
    format="%(asctime)s — %(levelname)s — %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ── Read secrets from environment variables ───────────────────────────────────
TELEGRAM_TOKEN   = os.environ.get("TELEGRAM_TOKEN", "")
ALLOWED_USER_ID  = os.environ.get("ALLOWED_USER_ID", "")
TIMEZONE         = os.environ.get("TIMEZONE", "Asia/Jakarta")

if not TELEGRAM_TOKEN:
    raise ValueError("TELEGRAM_TOKEN environment variable is not set!")

# ── Helpers ───────────────────────────────────────────────────────────────────

def is_allowed(update: Update) -> bool:
    if not ALLOWED_USER_ID:
        return True
    try:
        return update.effective_user.id == int(ALLOWED_USER_ID)
    except ValueError:
        return True


def parse_amount(token: str):
    token = token.lower().strip().replace(",", "").replace(".", "")
    suffixes = [
        ("miliar", 1_000_000_000), ("juta", 1_000_000),
        ("ribu", 1_000), ("rb", 1_000), ("jt", 1_000_000),
        ("m", 1_000_000), ("k", 1_000), ("b", 1_000_000_000),
    ]
    for suf, mult in suffixes:
        if token.endswith(suf):
            try:
                return float(token[:-len(suf)]) * mult
            except ValueError:
                return None
    try:
        return float(token)
    except ValueError:
        return None


def detect_category(keyword: str):
    kw = keyword.lower().strip()
    if kw in CATEGORY_MAP:
        return CATEGORY_MAP[kw]
    for k, v in CATEGORY_MAP.items():
        if k in kw or kw in k:
            return v
    return None


def parse_message(text: str):
    tokens = text.strip().split()
    if len(tokens) < 2:
        return None

    PREFIXES = {
        "income": ("INCOME", "Other Income"),
        "pemasukan": ("INCOME", "Other Income"),
        "masuk": ("INCOME", "Other Income"),
        "terima": ("INCOME", "Other Income"),
        "invest": ("SAVING", "Other Investment"),
        "investasi": ("SAVING", "Other Investment"),
        "nabung": ("SAVING", "Bank Deposit / Savings"),
        "saving": ("SAVING", "Bank Deposit / Savings"),
        "spend": None, "keluar": None, "bayar": None,
        "buy": None, "beli": None,
    }

    i = 0
    forced_type = None
    if tokens[0].lower() in PREFIXES:
        forced_type = PREFIXES[tokens[0].lower()]
        i = 1

    # Find amount
    amount = None
    amount_idx = -1
    for j in range(i, min(i + 3, len(tokens))):
        amt = parse_amount(tokens[j])
        if amt and amt > 0:
            amount = amt
            amount_idx = j
            break
    if amount is None:
        return None

    remaining = tokens[amount_idx + 1:]
    if not remaining and forced_type:
        return {"amount": amount, "cat_type": forced_type[0],
                "sub_cat": forced_type[1], "description": "Transaction"}
    if not remaining:
        return None

    cat_info = None
    cat_idx = 0
    for idx, token in enumerate(remaining):
        info = detect_category(token)
        if info:
            cat_info = info
            cat_idx = idx
            break

    if cat_info is None and forced_type:
        cat_info = forced_type
    if cat_info is None:
        return None

    final_type = forced_type[0] if forced_type else cat_info[0]
    final_sub  = cat_info[1]

    desc_tokens = [t for idx, t in enumerate(remaining) if idx != cat_idx]
    description = " ".join(desc_tokens).strip() or remaining[cat_idx].capitalize()

    return {"amount": amount, "cat_type": final_type,
            "sub_cat": final_sub, "description": description}


def type_emoji(cat_type: str) -> str:
    return {"INCOME": "💰", "EXPENSE": "💸", "SAVING": "📈"}.get(cat_type, "💳")


def build_keyboard(amount, description, cat_type, sub_cat, date):
    desc_short = description[:18] if len(description) > 18 else description
    data = f"confirm|{amount}|{desc_short}|{cat_type}|{sub_cat}|{date}"
    if len(data.encode()) > 64:
        data = f"confirm|{amount}|tx|{cat_type}|{sub_cat}|{date}"
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Confirm", callback_data=data),
         InlineKeyboardButton("❌ Cancel",  callback_data="cancel")]
    ])

# ── Command handlers ──────────────────────────────────────────────────────────

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update): return
    await update.message.reply_text(
        "👋 *Welcome to your Personal Finance Bot!*\n\n"
        "Just type a transaction in plain text and I'll save it to your Google Sheet.\n\n"
        "━━━━━━━━━━━━━━━━━━━━━\n"
        "📝 *QUICK EXAMPLES*\n"
        "━━━━━━━━━━━━━━━━━━━━━\n"
        "`50000 food warung padang`\n"
        "`income 15jt salary gaji`\n"
        "`invest 2jt stocks BBCA`\n"
        "`150rb cafe starbucks`\n"
        "`cicilan 3jt kpr BCA`\n\n"
        "━━━━━━━━━━━━━━━━━━━━━\n"
        "📊 *COMMANDS*\n"
        "━━━━━━━━━━━━━━━━━━━━━\n"
        "/summary — This month P&L\n"
        "/today — Today's spending\n"
        "/last — Last 5 entries\n"
        "/categories — All keywords\n"
        "/help — Usage guide\n\n"
        "_Amounts: 50k, 150rb, 1.5jt, 2m all work!_",
        parse_mode="Markdown"
    )


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update): return
    await update.message.reply_text(
        "📖 *HOW TO LOG TRANSACTIONS*\n\n"
        "*Format 1 — Expense (most common):*\n"
        "`<amount> <keyword> <description>`\n"
        "Example: `75000 makan nasi padang`\n\n"
        "*Format 2 — Income:*\n"
        "`income <amount> <keyword> <desc>`\n"
        "Example: `income 15000000 salary bulan ini`\n\n"
        "*Format 3 — Investment/Saving:*\n"
        "`invest <amount> <keyword> <desc>`\n"
        "Example: `invest 2jt stocks beli BBCA`\n\n"
        "*Amount shortcuts:*\n"
        "`50k` or `50rb` = 50,000\n"
        "`1.5jt` or `1.5m` = 1,500,000\n"
        "`2jt` = 2,000,000\n\n"
        "Use /categories to see all keywords.",
        parse_mode="Markdown"
    )


async def cmd_categories(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update): return
    lines = ["📂 *CATEGORY KEYWORDS*\n"]
    for group, items in CATEGORIES_DISPLAY.items():
        lines.append(f"*{group}*")
        for keywords, sub_cat in items:
            lines.append(f"  `{keywords}` → {sub_cat}")
        lines.append("")
    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def cmd_summary(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update): return
    msg = await update.message.reply_text("⏳ Fetching monthly summary...")
    try:
        s = sh.get_monthly_summary()
        net_emoji = "🟢" if s.get("net", 0) >= 0 else "🔴"
        text = (
            f"📊 *{s.get('month', 'This Month')} — Monthly P&L*\n\n"
            f"💰 Income:       `{sh.format_idr(s.get('income', 0))}`\n"
            f"💸 Expenses:     `{sh.format_idr(s.get('expense', 0))}`\n"
            f"📈 Savings:      `{sh.format_idr(s.get('saving', 0))}`\n"
            f"━━━━━━━━━━━━━━━━━━━━━\n"
            f"{net_emoji} Net Income:    `{sh.format_idr(s.get('net', 0))}`\n"
            f"🎯 Savings Rate: `{s.get('savings_rate', 0):.1f}%`"
        )
        await msg.edit_text(text, parse_mode="Markdown")
    except Exception as e:
        await msg.edit_text(f"❌ Error: {e}")


async def cmd_today(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update): return
    msg = await update.message.reply_text("⏳ Fetching today's data...")
    try:
        data = sh.get_today_summary()
        txns = data.get("transactions", [])
        if not txns:
            await msg.edit_text(f"📅 *{data.get('date', 'Today')}*\n\nNo transactions yet today.", parse_mode="Markdown")
            return
        lines = [f"📅 *Today — {data.get('date', '')}*\n"]
        for t in txns:
            emoji = type_emoji(t.get("cat", ""))
            lines.append(f"{emoji} {t.get('desc', '')} — `{sh.format_idr(t.get('amount', 0))}`")
            lines.append(f"   _{t.get('sub', '')}_")
        lines.append(f"\n💸 Total spent: `{sh.format_idr(data.get('total_spend', 0))}`")
        await msg.edit_text("\n".join(lines), parse_mode="Markdown")
    except Exception as e:
        await msg.edit_text(f"❌ Error: {e}")


async def cmd_last(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update): return
    try:
        rows = sh.get_last_transactions(5)
        if not rows:
            await update.message.reply_text("No transactions found yet.")
            return
        lines = ["🕐 *Last 5 Transactions*\n"]
        for row in reversed(rows):
            date  = row[0] if len(row) > 0 else "-"
            desc  = row[1] if len(row) > 1 else "-"
            cat   = row[2] if len(row) > 2 else "-"
            sub   = row[3] if len(row) > 3 else "-"
            try:
                amt = float(str(row[5]).replace(",", "")) if len(row) > 5 else 0
            except ValueError:
                amt = 0
            lines.append(f"{type_emoji(cat)} `{date}` — {desc}")
            lines.append(f"   {sh.format_idr(amt)} _({sub})_")
        await update.message.reply_text("\n".join(lines), parse_mode="Markdown")
    except Exception as e:
        await update.message.reply_text(f"❌ Error: {e}")

# ── Message handler ───────────────────────────────────────────────────────────

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_allowed(update):
        await update.message.reply_text("⛔ Unauthorized.")
        return

    text = update.message.text.strip()
    parsed = parse_message(text)

    if parsed is None:
        await update.message.reply_text(
            "🤔 I couldn't understand that.\n\n"
            "Try: `50000 food warung` or `/help`",
            parse_mode="Markdown"
        )
        return

    tz    = pytz.timezone(TIMEZONE)
    today = datetime.now(tz).strftime("%Y-%m-%d")
    emoji = type_emoji(parsed["cat_type"])

    await update.message.reply_text(
        f"{emoji} *Confirm Transaction*\n\n"
        f"📅 Date:     `{today}`\n"
        f"📝 Desc:     {parsed['description']}\n"
        f"🏷 Category: {parsed['sub_cat']}\n"
        f"💵 Amount:   `{sh.format_idr(parsed['amount'])}`\n"
        f"📌 Type:     {parsed['cat_type']}",
        parse_mode="Markdown",
        reply_markup=build_keyboard(
            parsed["amount"], parsed["description"],
            parsed["cat_type"], parsed["sub_cat"], today
        )
    )

# ── Callback handler ──────────────────────────────────────────────────────────

async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "cancel":
        await query.edit_message_text("❌ Transaction cancelled.")
        return

    if query.data.startswith("confirm|"):
        parts = query.data.split("|")
        if len(parts) < 6:
            await query.edit_message_text("⚠️ Error: bad data.")
            return
        _, amount_str, description, cat_type, sub_cat, date = parts[:6]
        amount   = float(amount_str)
        txn_type = "Credit" if cat_type == "INCOME" else "Debit"
        try:
            sh.append_transaction(date, description, cat_type, sub_cat, txn_type, amount)
            emoji = type_emoji(cat_type)
            await query.edit_message_text(
                f"✅ *Saved to Google Sheet!*\n\n"
                f"{emoji} {description}\n"
                f"`{sh.format_idr(amount)}` — {sub_cat}\n"
                f"📅 {date}",
                parse_mode="Markdown"
            )
        except Exception as e:
            await query.edit_message_text(
                f"❌ *Failed to save*\n\n"
                f"Error: `{str(e)[:200]}`\n\n"
                f"Check your WEBAPP_URL in Railway Variables.",
                parse_mode="Markdown"
            )

# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(CommandHandler("start",      cmd_start))
    app.add_handler(CommandHandler("help",       cmd_help))
    app.add_handler(CommandHandler("categories", cmd_categories))
    app.add_handler(CommandHandler("summary",    cmd_summary))
    app.add_handler(CommandHandler("today",      cmd_today))
    app.add_handler(CommandHandler("last",       cmd_last))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    logger.info("🤖 Bot is running...")
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
