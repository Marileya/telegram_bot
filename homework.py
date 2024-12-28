from datetime import datetime
from http import HTTPStatus
import logging
import os
import sys
import time

from dotenv import load_dotenv
import requests
import telebot


load_dotenv()


PRACTICUM_TOKEN = os.getenv('PRACTICUM_TOKEN')
TELEGRAM_TOKEN = os.getenv('TELEGRAM_TOKEN')
TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID')

RETRY_PERIOD = 600
ENDPOINT = 'https://practicum.yandex.ru/api/user_api/homework_statuses/'
HEADERS = {'Authorization': f'OAuth {PRACTICUM_TOKEN}'}


HOMEWORK_VERDICTS = {
    'approved': 'Работа проверена: ревьюеру всё понравилось. Ура!',
    'reviewing': 'Работа взята на проверку ревьюером.',
    'rejected': 'Работа проверена: у ревьюера есть замечания.'
}


UNAVAILABILITY_TOKEN = ('Отсутствуют обязательные переменные '
                        'окружения: {tokens}.\n'
                        'Программа принудительно остановлена.')

API_ERROR = (f'Эндпоинт {ENDPOINT} недоступен. '
             'Код ответа API: {status}')

CONNECTING_ERROR = ('Ошибка ({err}) при запросе к API.')

FROM_DATE_ERROR = ('Неверная временная метка. Код ошибки {status}')

TOKEN_ERROR = ('Предоставлен неверный токен. Код ошибки {status}')

HOMEWORK_ERROR = ('API вернул код {status}')

SEND_MESSAGE = ('Бот отправил сообщение {message}')

MESSAGE_ERROR = ('Ошибка отправки сообщения. {error}')

TYPE_ERROR = ('Неверный тип значения {key}. Тип полученных данных - {type}')

KEY_ERROR = ('Нет ключа {key} в ответе.')

UNEXPECTED_STATUS = ('Неожиданный статус ({status}) домашней работы.')


def check_tokens():
    """Проверка наличия переменных окружения."""
    unavailability_token = []
    for token in ['PRACTICUM_TOKEN', 'TELEGRAM_TOKEN', 'TELEGRAM_CHAT_ID']:
        if not globals()[token]:
            unavailability_token.append(token)
    if unavailability_token:
        tokens = ', '.join(unavailability_token)
        logging.critical(UNAVAILABILITY_TOKEN.format(tokens=tokens))
        raise KeyError(
            UNAVAILABILITY_TOKEN.format(tokens=tokens)
        )


def send_message(bot, message):
    """Функция для отправки сообщения в Телеграм."""
    try:
        bot.send_message(TELEGRAM_CHAT_ID, message)
        logging.debug(SEND_MESSAGE.format(message=message))
        return True
    except Exception as error:
        logging.error(MESSAGE_ERROR.format(error=error))
        return False


def get_api_answer(timestamp):
    """Проверка статуса ответа от API Практикум.Домашка."""
    payload = {'from_date': timestamp}

    try:
        homework_statuses = requests.get(
            ENDPOINT,
            headers=HEADERS,
            params=payload)
    except requests.RequestException as err:
        raise ConnectionError(CONNECTING_ERROR.format(err=err))

    status = homework_statuses.status_code

    if status == HTTPStatus.OK:
        try:
            isinstance(homework_statuses.json(), dict)
            return homework_statuses.json()
        except Exception:
            raise TypeError(TYPE_ERROR.format(key='response',
                            type=type(homework_statuses.json())))

    if status == HTTPStatus.NOT_FOUND:
        raise ConnectionError(API_ERROR.format(status=status))

    if status == HTTPStatus.BAD_REQUEST:
        raise ValueError(FROM_DATE_ERROR.format(status=status))

    if status == HTTPStatus.UNAUTHORIZED:
        raise ValueError(TOKEN_ERROR.format(status=status))

    if status in (HTTPStatus.NO_CONTENT, HTTPStatus.INTERNAL_SERVER_ERROR):
        raise ValueError(HOMEWORK_ERROR.format(status=status))


def check_response(response):
    """Проверка ключей и типов данных в ответе от API."""
    # Пришлось оставить проверку и тут,
    # т.к. встроенные тесты не проходят без нее
    if not isinstance(response, dict):
        raise TypeError(TYPE_ERROR.format(key='response', type=type(response)))

    for name in ('homeworks', 'current_date'):
        if name not in response:
            raise KeyError(KEY_ERROR.format(key=name))

    homeworks = response['homeworks']
    current_date = response['current_date']

    if not isinstance(homeworks, list):
        raise TypeError(TYPE_ERROR.format(key=homeworks, type=type(homeworks)))

    if not isinstance(current_date, int):
        raise TypeError(TYPE_ERROR.format(key=current_date,
                                          type=type(current_date)))

    if not homeworks:
        converted_date = datetime.fromtimestamp(current_date)
        logging.debug(f"На дату {converted_date} список homeworks пуст.")

    return homeworks


def parse_status(homework):
    """Проверка изменения статуса домашней работы."""
    for name in ('homework_name', 'status'):
        if name not in homework:
            raise KeyError(KEY_ERROR.format(key=name))

    homework_name = homework['homework_name']
    status = homework['status']
    if status not in HOMEWORK_VERDICTS:
        raise ValueError(UNEXPECTED_STATUS.format(status=status))

    verdict = HOMEWORK_VERDICTS[status]

    return f'Изменился статус проверки работы "{homework_name}". {verdict}'


def main():
    """Основная логика работы бота."""
    check_tokens()
    bot = telebot.TeleBot(TELEGRAM_TOKEN)
    timestamp = int(time.time())
    previous_error = ''
    previous_status = ''

    while True:
        try:
            api_answer = get_api_answer(timestamp)
            homeworks = check_response(api_answer)
            if homeworks:
                message = parse_status(homeworks[0])
                if previous_status != homeworks[0]['status']:
                    if send_message(bot, message):
                        previous_status = homeworks[0]['status']
                        timestamp = api_answer['current_date']

        except Exception as error:
            message = f'Сбой в работе программы: {error}'
            logging.error(error)
            if error.args[0] != previous_error:
                if send_message(bot, message):
                    previous_error = error.args[0]

        finally:
            time.sleep(RETRY_PERIOD)


if __name__ == '__main__':
    logger = logging.getLogger()
    logger.setLevel(logging.DEBUG)
    stream_handler = logging.StreamHandler(sys.stdout)
    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)
    main()
