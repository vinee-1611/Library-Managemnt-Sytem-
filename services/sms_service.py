import logging
import requests
from flask import current_app

logger = logging.getLogger(__name__)


class SMSProviderInterface:
    def send(self, to_number, message):
        raise NotImplementedError


class TwilioSMSProvider(SMSProviderInterface):
    def send(self, to_number, message):
        try:
            from twilio.rest import Client
            account_sid = current_app.config.get('SMS_API_KEY')
            auth_token = current_app.config.get('SMS_API_SECRET')
            sender = current_app.config.get('SMS_SENDER_ID')
            if not account_sid or not auth_token or not sender:
                return False, 'Twilio credentials not configured'
            client = Client(account_sid, auth_token)
            client.messages.create(body=message, from_=sender, to=to_number)
            return True, 'SMS sent via Twilio'
        except ImportError:
            logger.error('twilio package not installed')
            return False, 'Twilio SDK not installed'
        except Exception as e:
            logger.error(f'Twilio SMS error: {str(e)}')
            return False, str(e)


class GenericSMSProvider(SMSProviderInterface):
    def send(self, to_number, message):
        api_url = current_app.config.get('SMS_API_URL', '')
        api_key = current_app.config.get('SMS_API_KEY')
        sender_id = current_app.config.get('SMS_SENDER_ID')
        if not api_url or not api_key:
            return False, 'SMS provider not configured'
        try:
            payload = {
                'api_key': api_key,
                'sender': sender_id,
                'to': to_number,
                'message': message
            }
            resp = requests.post(api_url, data=payload, timeout=15)
            if resp.status_code == 200:
                return True, 'SMS sent'
            return False, f'Provider returned {resp.status_code}'
        except Exception as e:
            logger.error(f'Generic SMS error: {str(e)}')
            return False, str(e)


class SMSProviderFactory:
    @staticmethod
    def create():
        provider_name = current_app.config.get('SMS_PROVIDER', '').lower()
        if provider_name == 'twilio':
            return TwilioSMSProvider()
        if provider_name in ('generic', 'msg91', 'textlocal', 'india', 'sms_api'):
            return GenericSMSProvider()
        return None