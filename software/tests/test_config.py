import pytest
from yamper import config


def _base_env(**overrides):
    env = {
        "LLM_PROVIDER": "openrouter",
        "AUDIO_PROVIDER": "free",
        "OPENROUTER_API_KEY": "test-openrouter-key",
    }
    env.update(overrides)
    return env


def test_defaults_parse_without_optional_keys():
    cfg = config.load_config({})
    assert cfg.llm_provider == "openrouter"
    assert cfg.stt_provider == "free"
    assert cfg.tts_provider == "free"
    assert cfg.chat_model == "" and cfg.brain == "free"  # nothing costs money by itself
    assert cfg.max_history_turns == 10
    assert cfg.mic_device_index is None
    assert cfg.speaker_device_index is None
    assert cfg.oled_left_addr == 0x3C
    assert cfg.oled_right_addr == 0x3D
    assert cfg.portal_port == 8080
    assert cfg.site_url == "https://yamper.ssoggy.com"
    assert cfg.follow_up_seconds == 8.0
    assert cfg.talk_mode == "auto"
    assert cfg.idle_shutdown_minutes == 0.0


def test_provider_models_and_stt_tts_overrides():
    cfg = config.load_config(
        {
            "LLM_PROVIDER": "HackClub",
            "AUDIO_PROVIDER": "openai",
            "STT_PROVIDER": "free",
            "TTS_PROVIDER": "OPENAI",
            "MAX_HISTORY": "4",
            "MAX_HISTORY_CHARS": "1200",
            "MAX_HISTORY_TOKENS": "300",
            "MIC_DEVICE_INDEX": "2",
            "SPEAKER_DEVICE_INDEX": " 5 ",
            "STT_TIMEOUT": "2.5",
            "RETRY_ATTEMPTS": "1",
            "TALK_MODE": "hold",
            "FOLLOW_UP_SECONDS": "0",
            "OWNER_NAME": " Sam ",
            "ROBOT_NAME": "Pip",
            "IDLE_SHUTDOWN_MINUTES": "15",
        }
    )
    assert cfg.llm_provider == "hackclub"
    assert cfg.chat_model == "qwen/qwen-2.5-72b-instruct"
    assert cfg.stt_provider == "free"
    assert cfg.tts_provider == "openai"
    assert cfg.max_history_turns == 4
    assert cfg.max_history_chars == 1200
    assert cfg.max_history_tokens == 300
    assert cfg.mic_device_index == 2
    assert cfg.speaker_device_index == 5
    assert cfg.stt_timeout == 2.5
    assert cfg.retry_attempts == 1
    assert cfg.talk_mode == "hold"
    assert cfg.follow_up_seconds == 0.0
    assert cfg.owner_name == "Sam"
    assert cfg.robot_name == "Pip"
    assert cfg.idle_shutdown_minutes == 15.0


def test_openai_and_mock_chat_models_and_default_audio_models():
    assert config.load_config({"LLM_PROVIDER": "openai"}).chat_model == "chat-latest"
    assert config.load_config({"LLM_PROVIDER": "mock"}).chat_model == "mock"
    cfg = config.load_config({"AUDIO_PROVIDER": "openrouter", "TTS_VOICE": "af_bella"})
    assert cfg.tts_provider == "openrouter"
    assert cfg.tts_voice == "af_bella"
    assert config.DEFAULT_STT_MODELS["openrouter"] == "openai/whisper-large-v3-turbo"
    assert config.DEFAULT_TTS_MODELS["openai"] == "gpt-4o-mini-tts"


def test_keys_are_trimmed_and_unquoted():
    cfg = config.load_config(
        {
            "OPENAI_API_KEY": ' "sk-live-abc\n def" ',
            "HACKCLUB_API_KEY": "'sk-hc-real'",
            "MODEL_UNUSED": "x",
            "CHAT_MODEL": "gpt-4.1-mini",
        }
    )
    assert cfg.openai_api_key == "sk-live-abcdef"
    assert cfg.hackclub_api_key == "sk-hc-real"
    assert cfg.chat_model == "gpt-4.1-mini"


def test_model_name_validation():
    with pytest.raises(config.ConfigError, match="CHAT_MODEL"):
        config.load_config({"CHAT_MODEL": "bad model!"})


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("MIC_DEVICE_INDEX", "abc"),
        ("SPEAKER_DEVICE_INDEX", "-1"),
        ("MAX_HISTORY", "-2"),
        ("MAX_HISTORY_CHARS", "0"),
        ("STT_TIMEOUT", "0"),
        ("RETRY_ATTEMPTS", "0"),
        ("WIFI_CHECK_TIMEOUT", "nan-not-number"),
        ("TALK_MODE", "shout"),
        ("VOLUME", "101"),
        ("BRIGHTNESS", "0"),
        ("PORTAL_PORT", "70000"),
        ("SPEECH_RATE", "0.1"),
    ],
)
def test_invalid_values_raise_clear_config_error(name, value):
    with pytest.raises(config.ConfigError, match=name):
        config.load_config({name: value})


def test_invalid_provider_and_port_and_duplicate_oled():
    with pytest.raises(config.ConfigError, match="LLM_PROVIDER"):
        config.load_config({"LLM_PROVIDER": "unknown"})
    with pytest.raises(config.ConfigError, match="AUDIO_PROVIDER"):
        config.load_config({"AUDIO_PROVIDER": "whisper"})
    with pytest.raises(config.ConfigError, match="STT_PROVIDER"):
        config.load_config({"STT_PROVIDER": "bogus"})
    with pytest.raises(config.ConfigError, match="WIFI_SETUP_PORT"):
        config.load_config({"WIFI_SETUP_PORT": "70000"})
    with pytest.raises(config.ConfigError, match="OLED_LEFT_ADDR"):
        config.load_config({"OLED_LEFT_ADDR": "0x3c", "OLED_RIGHT_ADDR": "0x3c"})


@pytest.mark.parametrize(
    "placeholder",
    ["", "   ", "sk-your-key-here", "sk-or-your-key-here", "sk-hc-...", "AIza-your-key-here"],
)
def test_placeholder_detection(placeholder):
    assert config.is_placeholder_secret(placeholder)


def test_real_key_not_placeholder():
    assert not config.is_placeholder_secret("sk-live-abc123")


def test_validate_api_keys_accepts_openrouter_with_valid_key():
    config.validate_api_keys(config.load_config(_base_env()))


def test_validate_api_keys_rejects_missing_or_placeholder_openai_key():
    env = {
        "LLM_PROVIDER": "openai",
        "AUDIO_PROVIDER": "free",
        "OPENAI_API_KEY": "sk-your-key-here",
    }
    with pytest.raises(config.ConfigError) as exc:
        config.validate_api_keys(config.load_config(env))
    message = str(exc.value)
    assert "OPENAI_API_KEY" in message
    assert "placeholder" in message
    assert "sk-your-key-here" not in message
    assert str(config.ENV_FILE) in message


def test_validate_api_keys_requires_openai_key_for_openai_audio():
    env = {
        "LLM_PROVIDER": "hackclub",
        "HACKCLUB_API_KEY": "real-hackclub-key",
        "AUDIO_PROVIDER": "openai",
    }
    with pytest.raises(config.ConfigError, match="OPENAI_API_KEY"):
        config.validate_api_keys(config.load_config(env))


def test_validate_api_keys_requires_selected_llm_provider_key():
    with pytest.raises(config.ConfigError, match="OPENROUTER_API_KEY"):
        config.validate_api_keys(config.load_config({}))
    with pytest.raises(config.ConfigError, match="HACKCLUB_API_KEY"):
        config.validate_api_keys(
            config.load_config(
                {"LLM_PROVIDER": "hackclub", "HACKCLUB_API_KEY": "sk-hc-your-key-here"}
            )
        )


def test_free_audio_and_mock_provider_do_not_require_keys():
    config.validate_api_keys(config.load_config({"LLM_PROVIDER": "mock", "AUDIO_PROVIDER": "free"}))


def test_canonical_env_file_and_template_exist_and_cover_options():
    assert config.ENV_FILE.name == ".env"
    assert config.ENV_FILE.parent.name == "software"
    template = config.ENV_FILE.with_name(".env.example")
    assert template.is_file()
    assert not (template.parent.parent / ".env.example").exists()
    text = template.read_text()
    assert "OPENAI_API_KEY=sk-your-key-here" in text
    assert "software/.env" in text
    for name in (
        "FOLLOW_UP_SECONDS",
        "TALK_MODE",
        "OWNER_NAME",
        "TIMEZONE",
        "VOLUME",
        "BRIGHTNESS",
        "IDLE_SLEEP_SECONDS",
        "IDLE_SHUTDOWN_MINUTES",
        "PORTAL_PORT",
        "UPDATE_REMOTE",
        "WIFI_SETUP_AP_PASSWORD",
        "SOUNDS",
        "LEARN_FROM_CHAT",
    ):
        assert name in text


def test_oled_addresses_accept_hex_as_printed_by_i2cdetect():
    cfg = config.load_config({"OLED_LEFT_ADDR": "0x3d", "OLED_RIGHT_ADDR": "0x3C"})
    assert (cfg.oled_left_addr, cfg.oled_right_addr) == (0x3D, 0x3C)


def test_setup_hotspot_password_length_is_validated():
    assert config.load_config({"WIFI_SETUP_AP_PASSWORD": ""}).wifi_setup_ap_password == ""
    with pytest.raises(config.ConfigError, match="WIFI_SETUP_AP_PASSWORD"):
        config.load_config({"WIFI_SETUP_AP_PASSWORD": "short"})


def test_battery_thresholds_validate():
    cfg = config.load_config(
        {
            "BATTERY_LOW_PERCENT": "25",
            "BATTERY_CRITICAL_PERCENT": "10",
            "BATTERY_POLL_SECONDS": "30",
        }
    )
    assert cfg.battery_low_percent == 25.0
    assert cfg.battery_critical_percent == 10.0
    assert cfg.battery_poll_seconds == 30.0
    with pytest.raises(config.ConfigError, match="BATTERY_CRITICAL_PERCENT"):
        config.load_config({"BATTERY_LOW_PERCENT": "10", "BATTERY_CRITICAL_PERCENT": "20"})
    with pytest.raises(config.ConfigError, match="BATTERY_LOW_PERCENT"):
        config.load_config({"BATTERY_LOW_PERCENT": "101"})
