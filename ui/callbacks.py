from aiogram.filters.callback_data import CallbackData


class MenuCB(CallbackData, prefix="m"):
    action: str  # home | translate | languages | history | plan | help | noop


class LangCB(CallbackData, prefix="l"):
    action: str  # open | page | pick | search | cancel | swap
    role: str = "source"  # source | target | retarget
    code: str = ""
    page: int = 0
    tid: int = 0
    origin: str = "m"  # m=languages menu, t=translate prompt, r=result card, h=history detail


class ResultCB(CallbackData, prefix="r"):
    action: str  # card | swap | retry | close
    tid: int = 0


class HistoryCB(CallbackData, prefix="h"):
    action: str  # list | view | replay
    tid: int = 0
    page: int = 0


class AdminCB(CallbackData, prefix="a"):
    action: str  # stats | close
