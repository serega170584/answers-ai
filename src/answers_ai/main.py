from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from answers_ai.adapters.feedback_langfuse import LangfuseFeedbackSink
from answers_ai.adapters.jwt_verifier import JwtVerifier, load_public_key
from answers_ai.adapters.llm_openai_compat import OpenAICompatLLM
from answers_ai.adapters.ollama_readiness import OllamaReadiness
from answers_ai.adapters.retriever_memory import InMemoryRetriever
from answers_ai.api.errors import register_exception_handlers
from answers_ai.api.routes import answer, feedback, health
from answers_ai.application.answer_question import AnswerQuestion
from answers_ai.application.submit_feedback import SubmitFeedback
from answers_ai.config import JwtSettings, Settings
from answers_ai.observability.tracing import init_langfuse, shutdown_langfuse


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = Settings()  # при отсутствии обязательных настроек запуск завершается ошибкой
    # Ключ загружается до инициализации Langfuse: при проблеме с ключом запуск падает сразу
    # с понятным сообщением (JwtKeyError), не создавая фоновых потоков SDK.
    jwt_settings = JwtSettings()
    app.state.token_verifier = JwtVerifier(
        public_key=load_public_key(jwt_settings.jwt_public_key_path),
        issuer=jwt_settings.jwt_issuer,
        audience=jwt_settings.jwt_audience,
    )
    langfuse_client = init_langfuse(settings)
    llm = OpenAICompatLLM(
        base_url=settings.ollama_url,
        model=settings.model,
        timeout=settings.llm_timeout_seconds,
    )
    app.state.answer_question = AnswerQuestion(retriever=InMemoryRetriever(), llm=llm)
    app.state.submit_feedback = SubmitFeedback(LangfuseFeedbackSink(langfuse_client))
    # Клиент не соединяется при создании, поэтому старт не зависит от доступности Ollama.
    app.state.readiness = OllamaReadiness(base_url=settings.ollama_url, model=settings.model)
    try:
        yield
    finally:
        shutdown_langfuse(langfuse_client)


app = FastAPI(title="answers-ai", lifespan=lifespan)
register_exception_handlers(app)
app.include_router(answer.router)
app.include_router(feedback.router)
app.include_router(health.router)
