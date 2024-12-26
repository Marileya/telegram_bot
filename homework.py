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
    if unavailability_token != []:
        if len(unavailability_token) == 1:
            tokens = unavailability_token[0]
        else:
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

    if homework_statuses.status_code != HTTPStatus.OK:
        if homework_statuses.status_code == HTTPStatus.NOT_FOUND:
            logging.error(
                API_ERROR.format(status=homework_statuses.status_code)
            )
            raise ConnectionError(
                API_ERROR.format(status=homework_statuses.status_code)
            )

        elif homework_statuses.status_code == HTTPStatus.BAD_REQUEST:
            error = homework_statuses.json()["error"]["error"]
            logging.error(error)
            raise ValueError(error)

        elif homework_statuses.status_code == HTTPStatus.UNAUTHORIZED:
            error = homework_statuses.json()["message"]
            logging.error(error)
            raise ValueError(error)
        else:
            logging.error(
                HOMEWORK_ERROR.format(status=homework_statuses.status_code)
            )
            raise ValueError(
                HOMEWORK_ERROR.format(status=homework_statuses.status_code)
            )

    else:
        return homework_statuses.json()


def check_response(response):
    """Проверка ключей и типов данных в ответе от API."""
    if not isinstance(response, dict):
        logging.error(TYPE_ERROR.format(key='response', type=type(response)))
        raise TypeError(TYPE_ERROR.format(key='response', type=type(response)))

    homeworks = response.get("homeworks", None)
    if not isinstance(homeworks, list):
        logging.error(TYPE_ERROR.format(key='homeworks', type=type(homeworks)))
        raise TypeError(TYPE_ERROR.format(key='homeworks',
                                          type=type(homeworks)))

    if homeworks is None:
        logging.error(KEY_ERROR.format(key='homeworks'))
        raise KeyError(KEY_ERROR.format(key='homeworks'))
    elif homeworks == []:
        converted_date = datetime.fromtimestamp(response.get("current_date"))
        logging.debug(f"На дату {converted_date} список homeworks пуст.")

    return homeworks


def parse_status(homework):
    """Проверка изменения статуса домашней работы."""
    for name in ('homework_name', 'status'):
        if name not in homework:
            logging.error(KEY_ERROR.format(key=name))
            raise KeyError(KEY_ERROR.format(key=name))

    homework_name = homework['homework_name']
    status = homework['status']
    if status not in HOMEWORK_VERDICTS:
        logging.error(UNEXPECTED_STATUS.format(status=status))
        raise ValueError(UNEXPECTED_STATUS.format(status=status))

    verdict = HOMEWORK_VERDICTS[status]

    return f'Изменился статус проверки работы "{homework_name}". {verdict}'


def main():
    """Основная логика работы бота."""
    check_tokens()
    bot = telebot.TeleBot(TELEGRAM_TOKEN)
    timestamp = int(time.time())
    # timestamp = 0
    previous_error = ''
    previous_status = ''

    while True:
        try:
            api_answer = get_api_answer(timestamp)
            homeworks = check_response(api_answer)
            if homeworks != []:
                message = parse_status(homeworks[0])
                if previous_status != homeworks[0]['status']:
                    if send_message(bot, message):
                        previous_status = homeworks[0]['status']
                        timestamp = api_answer['current_date']

        except Exception as error:
            message = f'Сбой в работе программы: {error}'
            if error.args[0] != previous_error:
                if send_message(bot, message):
                    previous_error = error.args[0]

        finally:
            time.sleep(RETRY_PERIOD)


if __name__ == '__main__':
    logger = logging.getLogger(__name__)
    logger.setLevel(logging.DEBUG)
    stream_handler = logging.StreamHandler(sys.stdout)
    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)
    main()
