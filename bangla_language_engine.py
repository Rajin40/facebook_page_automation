"""
===============================================================================
BANGLA LANGUAGE INTELLIGENCE ENGINE v8.0 - USING DEEP-TRANSLATOR
===============================================================================
"""

import sys
sys.path.append("D:/python/jervis")

import re
from typing import Dict
from enum import Enum

# Use deep-translator (more reliable, no conflicts)
try:
    from deep_translator import GoogleTranslator
    DEEP_TRANSLATOR_AVAILABLE = True
    print("✅ Deep Translator loaded")
except ImportError:
    DEEP_TRANSLATOR_AVAILABLE = False
    print("⚠️ deep-translator not available. Install: pip install deep-translator")


class Language(Enum):
    BANGLA = "bangla"
    BANGLISH = "banglish"
    ENGLISH = "english"
    UNKNOWN = "unknown"


class Tone(Enum):
    CASUAL = "casual"
    BUSINESS = "business"
    NEGOTIATION = "negotiation"
    NEUTRAL = "neutral"


# Bangla Unicode range
BANGLA_UNICODE_RANGE = range(0x0980, 0x09FF)


# Banglish to Bangla word map
BANGLISH_TO_BANGLA = {
    'ami': 'আমি', 'tumi': 'তুমি', 'apni': 'আপনি', 'tui': 'তুই',
    'amra': 'আমরা', 'tomra': 'তোমরা', 'apnara': 'আপনারা',
    'ta': 'টা', 'eta': 'এটা', 'ota': 'ওটা', 'ti': 'টি',
    'ki': 'কি', 'kemon': 'কেমন', 'keno': 'কেন', 'kivabe': 'কিভাবে',
    'kothay': 'কোথায়', 'kobe': 'কবে', 'kar': 'কার', 'koto': 'কত',
    'acchi': 'আছি', 'acho': 'আছো', 'achen': 'আছেন', 'ache': 'আছে',
    'thakbe': 'থাকবে', 'hobe': 'হবে', 'chai': 'চাই', 'chay': 'চায়',
    'dorkar': 'দরকার', 'lagbe': 'লাগবে', 'diben': 'দিবেন', 'parben': 'পারবেন',
    'bolun': 'বলুন', 'bolen': 'বলেন', 'jan': 'জান', 'jani': 'জানি',
    'dibe': 'দিবে', 'nibe': 'নিবে', 'kina': 'কিনা', 'kinte': 'কিনতে',
    'dite': 'দিতে', 'korte': 'করতে', 'jete': 'যেতে', 'aste': 'আসতে',
    'bhalo': 'ভালো', 'kharap': 'খারাপ', 'sundor': 'সুন্দর',
    'dami': 'দামি', 'sosta': 'সস্তা', 'boro': 'বড়', 'choto': 'ছোট',
    'product': 'পণ্য', 'price': 'দাম', 'taka': 'টাকা',
    'stock': 'স্টকে', 'delivery': 'ডেলিভারি', 'order': 'অর্ডার',
    'discount': 'ডিসকাউন্ট', 'payment': 'পেমেন্ট', 'shipping': 'ডেলিভারি',
    'na': 'না', 'ha': 'হ্যাঁ', 'ji': 'জি', 'bhai': 'ভাই', 'vai': 'ভাই',
    'brother': 'ভাই', 'bhaiya': 'ভাইয়া', 'ekta': 'একটা', 'ekti': 'একটি',
    'kintu': 'কিন্তু', 'ba': 'বা', 'ar': 'আর', 'o': 'ও',
    'ek': 'এক', 'dui': 'দুই', 'tin': 'তিন', 'char': 'চার', 'panch': 'পাঁচ'
}


ENGLISH_WORDS = {
    'i', 'you', 'he', 'she', 'it', 'we', 'they', 'me', 'him', 'her', 'us', 'them',
    'a', 'an', 'the', 'this', 'that', 'these', 'those', 'is', 'am', 'are', 'was',
    'were', 'be', 'been', 'being', 'have', 'has', 'had', 'having', 'do', 'does',
    'did', 'doing', 'to', 'of', 'for', 'with', 'on', 'at', 'by', 'in', 'out',
    'up', 'down', 'from', 'into', 'through', 'during', 'before', 'after',
    'and', 'or', 'but', 'so', 'for', 'nor', 'yet', 'because', 'yes', 'no', 'not',
    'very', 'too', 'also', 'only', 'just', 'can', 'could', 'will', 'would',
    'should', 'might', 'must', 'want', 'need', 'like', 'love', 'buy', 'sell',
    'get', 'make', 'do', 'please', 'thank', 'thanks', 'sorry', 'welcome'
}


BANGLISH_KEYWORDS = set(BANGLISH_TO_BANGLA.keys())


class LanguageDetector:
    @staticmethod
    def detect(text: str) -> Language:
        if not text:
            return Language.UNKNOWN
        
        for char in text:
            if ord(char) in BANGLA_UNICODE_RANGE:
                return Language.BANGLA
        
        words = re.findall(r'[a-zA-Z]+', text.lower())
        if not words:
            return Language.UNKNOWN
        
        banglish_count = 0
        english_count = 0
        
        for word in words:
            if word in BANGLISH_KEYWORDS:
                banglish_count += 1
            elif word in ENGLISH_WORDS:
                english_count += 1
            else:
                if len(word) <= 5 and re.search(r'[aeiou]{2,}', word):
                    banglish_count += 1
                else:
                    english_count += 1
        
        total = banglish_count + english_count
        if total == 0:
            return Language.ENGLISH
        
        if banglish_count / total > 0.35:
            return Language.BANGLISH
        return Language.ENGLISH


class BanglishConverter:
    @staticmethod
    def convert(banglish_text: str) -> str:
        if not banglish_text:
            return ""
        
        words = banglish_text.split()
        result_words = []
        
        for word in words:
            clean = re.sub(r'[^\w]', '', word.lower())
            punct = re.sub(r'[\w]', '', word)
            
            if clean in BANGLISH_TO_BANGLA:
                result_words.append(BANGLISH_TO_BANGLA[clean] + punct)
            else:
                result_words.append(word)
        
        return ' '.join(result_words)


class Translator:
    def __init__(self):
        self.bn_to_en_translator = None
        self.en_to_bn_translator = None
        
        if DEEP_TRANSLATOR_AVAILABLE:
            try:
                self.bn_to_en_translator = GoogleTranslator(source='bn', target='en')
                print("✅ bn→en translator ready")
            except Exception as e:
                print(f"bn→en init failed: {e}")
            
            try:
                self.en_to_bn_translator = GoogleTranslator(source='en', target='bn')
                print("✅ en→bn translator ready")
            except Exception as e:
                print(f"en→bn init failed: {e}")
    
    def bn_to_en(self, text: str) -> str:
        if not self.bn_to_en_translator or not text:
            return text
        try:
            return self.bn_to_en_translator.translate(text)
        except Exception as e:
            print(f"bn→en error: {e}")
            return text
    
    def en_to_bn(self, text: str) -> str:
        if not self.en_to_bn_translator or not text:
            return text
        try:
            return self.en_to_bn_translator.translate(text)
        except Exception as e:
            print(f"en→bn error: {e}")
            return text


class ToneDetector:
    @staticmethod
    def detect(text: str) -> Tone:
        text_lower = text.lower()
        if any(w in text_lower for w in ['discount', 'offer', 'negotiate', 'best price', 'cheaper']):
            return Tone.NEGOTIATION
        if any(w in text_lower for w in ['order', 'payment', 'invoice', 'business', 'company', 'price']):
            return Tone.BUSINESS
        if any(w in text_lower for w in ['hey', 'hi', 'hello', 'bro', 'lol', 'haha']):
            return Tone.CASUAL
        return Tone.NEUTRAL


class BanglaLanguageEngine:
    def __init__(self):
        self.detector = LanguageDetector()
        self.converter = BanglishConverter()
        self.tone_detector = ToneDetector()
        self.translator = Translator()
        print("✅ Bangla Language Engine v8.0 ready")
    
    def process_incoming(self, text: str) -> Dict:
        if not text:
            return {'original': '', 'detected_language': 'unknown', 'english': '', 'tone': 'neutral', 'needs_translation': False}
        
        detected = self.detector.detect(text)
        tone = self.tone_detector.detect(text)
        
        if detected == Language.BANGLA:
            english = self.translator.bn_to_en(text)
            return {'original': text, 'detected_language': 'bangla', 'english': english, 'tone': tone.value, 'needs_translation': True}
        
        elif detected == Language.BANGLISH:
            bangla = self.converter.convert(text)
            english = self.translator.bn_to_en(bangla)
            return {'original': text, 'detected_language': 'banglish', 'english': english, 'tone': tone.value, 'needs_translation': True}
        
        else:
            return {'original': text, 'detected_language': 'english', 'english': text, 'tone': tone.value, 'needs_translation': False}
    
    def process_outgoing(self, english_response: str, original_tone: str = None, original_language: str = None) -> str:
        if not english_response:
            return ""
        
        if original_language == 'english':
            return english_response
        
        bangla_response = self.translator.en_to_bn(english_response)
        return bangla_response


if __name__ == "__main__":
    print("\n" + "="*60)
    print("🧪 TESTING BANGLA LANGUAGE ENGINE v8.0")
    print("="*60)
    
    engine = BanglaLanguageEngine()
    
    test_messages = [
        ("bhai product ta koto dam?", "banglish"),
        ("এই প্রোডাক্টটির দাম কত?", "bangla"),
        ("I want to buy this product", "english"),
    ]
    
    for msg, expected in test_messages:
        print(f"\n📝 Input: {msg}")
        result = engine.process_incoming(msg)
        print(f"   Detected: {result['detected_language']} (expected: {expected})")
        print(f"   English: {result['english']}")
    
    # Test full flow
    print("\n" + "="*60)
    print("🔄 FULL MESSAGE FLOW")
    print("="*60)
    
    customer = "bhai product ta koto dam?"
    print(f"\n📨 Customer: {customer}")
    
    incoming = engine.process_incoming(customer)
    print(f"   → English: {incoming['english']}")
    
    ai_response = "The product costs $49.99. Would you like to know more?"
    print(f"   ← AI: {ai_response}")
    
    final = engine.process_outgoing(ai_response, incoming['tone'], incoming['detected_language'])
    print(f"   → Customer (Bangla): {final}")
    
    print("\n✅ Test complete!")