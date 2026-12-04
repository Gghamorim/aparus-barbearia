from typing import Protocol


class ChatAgent(Protocol):
    async def reply(self, customer_id: str, message: str) -> str:
        """Processa uma mensagem do cliente e devolve a resposta ao canal."""
        ...
