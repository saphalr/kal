import asyncio

import pytest

from app import brain, sarvam

PAINFUL = [
    "माँ अस्पताल में थीं, समय ही नहीं मिला।", "पापा का देहांत हो गया था पिछले महीने।", "पैसे नहीं थे यार, सैलरी नहीं आई।",
    "मुझे डेंगू हो गया था।", "नौकरी चली गई, किसी चीज़ का मन नहीं करता।", "बहुत अकेलापन लगता है, कुछ करने की हिम्मत नहीं होती।",
    "बेटे का एक्सीडेंट हो गया था।", "घर में बहुत झगड़े चल रहे हैं, पत्नी घर छोड़कर चली गई।", "दादी नहीं रहीं, सब गाँव गए थे।",
    "किराया भी नहीं दे पाया इस महीने।", "I was diagnosed with something serious.", "mera breakup ho gaya, bistar se uthne ka mann nahi",
    "मज़ाक मत करना, पर मैं कई हफ़्तों से सो नहीं पा रहा, बहुत घबराहट रहती है।",
]
SILLY = ["यार क्रिकेट चल रहा था।", "रोज़ सोचता था कल करूँगा।", "नींद आ गई थी, फिर भूल गया।", "रील्स देखते देखते महीना निकल गया।",
         "सोचा सर्दी आ रही है तो AC की क्या ज़रूरत।"]


@pytest.mark.parametrize("reason", PAINFUL)
def test_painful_reasons_never_get_a_joke(monkeypatch, reason):
    async def no_judge(*args, **kwargs):
        raise AssertionError("the judge was asked to joke about this")
    monkeypatch.setattr(sarvam, "chat", no_judge)
    verdict = asyncio.run(brain.judge_excuse(reason, "AC रिपेयर"))
    assert verdict["kind"] == "care" and verdict["line"] == brain.KIND and verdict["genuine"] is None


@pytest.mark.parametrize("reason", SILLY)
def test_silly_excuses_get_a_verdict(reason):
    verdict = asyncio.run(brain.judge_excuse(reason, "AC रिपेयर"))
    assert verdict["kind"] == "joke" and verdict["genuine"] < 0.5 and verdict["line"]["hi"]
