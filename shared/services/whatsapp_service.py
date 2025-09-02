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

    def send_first_message_template(self, to_phone_e164: str) -> dict:
        """Send first message template with payment and contact information"""
        components = [
            {"type": "body", "parameters": [
                {"type": "text", "text": self.settings.direccion_presencial},
                {"type": "text", "text": self.settings.entidad_bancaria},
                {"type": "text", "text": self.settings.numero_de_referencia},
                {"type": "text", "text": self.settings.documento_de_identidad},
                {"type": "text", "text": self.settings.celular_asociado},
                {"type": "text", "text": self.settings.llave_transaccional},
                {"type": "text", "text": self.settings.llave_breve},
                {"type": "text", "text": self.settings.numero_celular},
            ]},
        ]
        
        return self.send_template_message(
            to_phone_e164,
            self.settings.whatsapp_first_message_template_name,
            self.settings.whatsapp_language_code,
            components
        )

    def send_invitation_template(self, to_phone_e164: str, therapist_name: str, invitation_url: str) -> dict:
        """Send invitation template with therapist name and registration link"""
        components = [
            {"type": "body", "parameters": [
                {"type": "text", "text": therapist_name}
            ]},
            {"type": "button", "sub_type": "url", "index": "0", "parameters": [
                {"type": "text", "text": invitation_url}
            ]}
        ]
        
        return self.send_template_message(
            to_phone_e164,
            self.settings.whatsapp_invitation_template,
            self.settings.whatsapp_language_code,
            components
        )


whatsapp_service = WhatsAppService()


