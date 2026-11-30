"""Approved Round 2 intents matching contracts/tools.schema.json."""

from enum import StrEnum


class Intent(StrEnum):
    CUSTOMER_BALANCE = "customer_balance"
    PRICE_HISTORY = "price_history"
    START_RECEIVING = "start_receiving"
    RECORD_RECEIVED = "record_received"
    SHOW_RECONCILIATION = "show_reconciliation"
    PROPOSE_CLAIM = "propose_claim"
    CONFIRM = "confirm"
    REJECT = "reject"
    CORRECT = "correct"
    STOP = "stop"
    REPEAT = "repeat"
    HELP = "help"

