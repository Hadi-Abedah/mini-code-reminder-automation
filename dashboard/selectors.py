"""Centralized selectors for the dashboard."""

EMAIL_INPUT = "input[type='email'], input[name='email'], input[name='username']"
PASSWORD_INPUT = "input[type='password'], input[name='password']"
LOGIN_BUTTON = "button[type='submit']"
LOGIN_BUTTON_NAME = "Let's Go!"
LOGIN_ERROR = "[role='alert'], .alert-danger, .error, .error-message"
MOBILE_DAY_CARD = "xpath=ancestor::div[contains(@class, 'overflow-hidden')][1]"
MOBILE_LESSON_CARD = "div.space-y-2.p-3 > div.rounded-2xl"
CURRENT_JOIN_LINK = "#teacher-next-lecture a[data-zoom-active]"
# Status dots for postponed and transferred-out lessons.
INACTIVE_LESSON_DOT = (
    "span.rounded-full.bg-gray-400, "
    "span.rounded-full.bg-slate-400, "
    "span.rounded-full.bg-orange-400"
)
