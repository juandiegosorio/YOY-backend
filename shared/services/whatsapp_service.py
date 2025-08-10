import requests
from shared.config.settings import get_settings


class WhatsAppService:
    def __init__(self) -> None:
        self.settings = get_settings()
        # Use v20.0 as requested
        self.base_url = f"https://graph.facebook.com/v20.0/{self.settings.whatsapp_phone_number_id}/messages"
        self.token = self.settings.whatsapp_permanent_token or self.settings.whatsapp_token

    def send_template_message(self, to_phone_e164: str, template_name: str, language_code: str, components: list) -> dict:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        }
        payload = {
            "messaging_product": "whatsapp",
            "to": to_phone_e164,
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": language_code},
                "components": components,
            },
        }
        resp = requests.post(self.base_url, json=payload, headers=headers, timeout=30)
        try:
            data = resp.json()
        except Exception:
            data = {"text": resp.text}
        if not resp.ok:
            raise Exception(f"WhatsApp API error {resp.status_code}: {data}")
        return data


whatsapp_service = WhatsAppService()


