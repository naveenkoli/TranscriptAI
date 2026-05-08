"""Base agent with retry logic and status tracking."""

import asyncio
from abc import ABC, abstractmethod
from typing import Any, Optional
from loguru import logger

from app.core.models import AgentStatus, AgentLog
from config.settings import settings


class BaseAgent(ABC):
    """Abstract base for all pipeline agents."""

    def __init__(self, name: str):
        self.name = name
        self.status = AgentStatus.IDLE
        self.max_retries = settings.max_retry_attempts
        self.retry_count = 0
        self.logs: list[AgentLog] = []

    def _log(self, status: AgentStatus, message: str, details: dict = None):
        entry = AgentLog(
            agent_name=self.name,
            status=status,
            message=message,
            retry_count=self.retry_count,
            details=details
        )
        self.logs.append(entry)
        logger.info(f"[{self.name}] {status.value}: {message}")

    async def execute(self, input_data: Any, **kwargs) -> Any:
        """Run the agent with automatic retry on failure."""
        self.status = AgentStatus.RUNNING
        self.retry_count = 0
        self._log(AgentStatus.RUNNING, f"Starting {self.name}")

        while self.retry_count <= self.max_retries:
            try:
                result = await self.process(input_data, **kwargs)
                self.status = AgentStatus.SUCCESS
                self._log(AgentStatus.SUCCESS, f"{self.name} completed successfully")
                return result

            except Exception as e:
                self.retry_count += 1
                if self.retry_count > self.max_retries:
                    self.status = AgentStatus.FAILED
                    self._log(
                        AgentStatus.FAILED,
                        f"{self.name} failed after {self.max_retries} retries: {str(e)}"
                    )
                    raise

                self.status = AgentStatus.RETRYING
                self._log(
                    AgentStatus.RETRYING,
                    f"Retry {self.retry_count}/{self.max_retries}: {str(e)}"
                )
                # Adjust parameters for retry
                kwargs = self.adjust_for_retry(kwargs, self.retry_count)
                await asyncio.sleep(1 * self.retry_count)  # Backoff

    @abstractmethod
    async def process(self, input_data: Any, **kwargs) -> Any:
        """Core processing logic. Override in subclasses."""
        pass

    def adjust_for_retry(self, kwargs: dict, retry_num: int) -> dict:
        """Adjust parameters for retry attempts. Override for custom logic."""
        return kwargs
