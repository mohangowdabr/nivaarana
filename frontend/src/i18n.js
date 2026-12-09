import { createContext, createElement, useContext, useState } from "react";

export const PATIENT_LANGUAGES = [
  { code: "en", label: "English", locale: "en-IN" },
  { code: "hi", label: "Hindi (हिन्दी)", locale: "hi-IN" },
  { code: "kn", label: "Kannada (ಕನ್ನಡ)", locale: "kn-IN" },
  { code: "ta", label: "Tamil (தமிழ்)", locale: "ta-IN" },
  { code: "te", label: "Telugu (తెలుగు)", locale: "te-IN" },
  { code: "ml", label: "Malayalam (മലയാളം)", locale: "ml-IN" },
  { code: "mr", label: "Marathi (मराठी)", locale: "mr-IN" },
  { code: "bn", label: "Bengali (বাংলা)", locale: "bn-IN" },
  { code: "gu", label: "Gujarati (ગુજરાતી)", locale: "gu-IN" },
  { code: "pa", label: "Punjabi (ਪੰਜਾਬੀ)", locale: "pa-IN" },
  { code: "or", label: "Odia (ଓଡ଼ିଆ)", locale: "or-IN" },
  { code: "ur", label: "Urdu (اردو)", locale: "ur-IN" },
];

export const UI_LANGUAGES = [
  { code: "en", short: "EN", label: "English" },
  { code: "hi", short: "हिं", label: "हिन्दी" },
  { code: "kn", short: "ಕನ್", label: "ಕನ್ನಡ" },
  { code: "ta", short: "தமி", label: "தமிழ்" },
];

export const TRANSLATIONS = {
  en: {
    nav_setup: "Setup",
    nav_upload: "Upload Rx",
    nav_today: "Today",
    nav_dashboard: "Caregiver",
    nav_refills: "Refills",
    logout: "Logout",
    today_title: "Today's Schedule",
    today_subtitle: "Monitor reminders sent to the patient's phone, call/alert them, or undo/log doses.",
    call_patient: "Call Patient",
    agent_call_btn: "Agent Call & Alert",
    sync_tg_btn: "Sync Telegram Replies",
    voice_cmd: "Voice Command",
    refresh: "Refresh",
    undo: "Undo",
    sos_btn: "SOS",
    sos_emergency: "EMERGENCY SOS",
    dashboard_title: "Caregiver Dashboard",
    setup_title: "Set up Nivaaran once. We remind their phone every day.",
    upload_title: "Upload Prescription",
    refills_title: "Medicine Refill Alerts & Caretaker Orders",
    notify_caretaker: "Notify Caretaker",
    notify_all_caretaker: "Send Low-Stock Alert to Caretaker",
    storage_title: "Medicine Storage Capacity & Direct Order",
    refill_title: "Refill & 2–3 Day Order Alerts",
    mobile_alerts_title: "Mobile Phone Alerts (SMS & Direct Phone)",
    send_test_sms: "Send Test Mobile Alert",
    order_1mg: "Order 1mg",
    order_pharmeasy: "Order PharmEasy",
    mark_ordered: "Mark Ordered",
    restock_30: "+30 Restock",
    chat_title: "Dr. GigglePill",
    chat_subtitle: "Funny Nivaaran Buddy (Not a real doctor!)",
    chat_placeholder: "Ask a question or ask for a pill joke...",
    login_title: "Nivaaran Sign In",
    login_subtitle: "Manage elderly medicine schedules, keypad phone calls, storage alerts & SOS in one place.",
    demo_login: "1-Click Demo Caregiver Login",
    disclaimer: "Not a substitute for a doctor.",
  },
  hi: {
    nav_setup: "सेटअप",
    nav_upload: "पर्ची अपलोड",
    nav_today: "आज की दवा",
    nav_dashboard: "केयरगिवर",
    nav_refills: "रीफिल अलर्ट",
    logout: "लॉगआउट",
    today_title: "आज का दवा शेड्यूल",
    today_subtitle: "मरीज़ के कीपैड फोन पर भेजे गए रिमाइंडर देखें, एजेंट कॉल करें या जवाब दर्ज करें।",
    call_patient: "मरीज़ को कॉल",
    agent_call_btn: "एजेंट कॉल और अलर्ट",
    sync_tg_btn: "टेलीग्राम जवाब जांचें",
    voice_cmd: "वॉइस कमांड",
    refresh: "रीफ्रेश",
    undo: "पूर्ववत करें (Undo)",
    sos_btn: "SOS",
    sos_emergency: "आपातकालीन SOS",
    dashboard_title: "केयरगिवर डैशबोर्ड",
    setup_title: "निवारण एक बार सेटअप करें। हम रोज़ उनके फोन पर याद दिलाएंगे।",
    upload_title: "डॉक्टर की पर्ची अपलोड करें",
    refills_title: "दवा रीफिल और केयरटेकर अलर्ट",
    notify_caretaker: "केयरटेकर को भेजें",
    notify_all_caretaker: "केयरटेकर को रीफिल अलर्ट भेजें",
    storage_title: "दवा स्टॉक क्षमता और सीधा ऑर्डर",
    refill_title: "रीफिल और 2–3 दिन ऑर्डर अलर्ट",
    mobile_alerts_title: "मोबाइल फोन अलर्ट (SMS और फोन)",
    send_test_sms: "टेस्ट मोबाइल अलर्ट भेजें",
    order_1mg: "1mg पर ऑर्डर",
    order_pharmeasy: "PharmEasy ऑर्डर",
    mark_ordered: "ऑर्डर किया",
    restock_30: "+30 रीस्टॉक",
    chat_title: "डॉ. गिगलपिल",
    chat_subtitle: "मज़ेदार निवारण साथी (असली डॉक्टर नहीं!)",
    chat_placeholder: "दवा या जोक के बारे में पूछें...",
    login_title: "निवारण लॉगिन",
    login_subtitle: "बुजुर्गों की दवा, कीपैड कॉल, स्टॉक अलर्ट और SOS एक जगह संभालें।",
    demo_login: "1-क्लिक डेमो केयरगिवर लॉगिन",
    disclaimer: "यह डॉक्टर का विकल्प नहीं है।",
  },
  kn: {
    nav_setup: "ಸೆಟಪ್",
    nav_upload: "ಚೀಟಿ ಅಪ್ಲೋಡ್",
    nav_today: "ಇಂದಿನ ಔಷಧಿ",
    nav_dashboard: "ಕೇರ್‌ಗಿವರ್",
    nav_refills: "ರೀಫಿಲ್ ಅಲರ್ಟ್",
    logout: "ಲಾಗ್ ಔಟ್",
    today_title: "ಇಂದಿನ ಔಷಧಿ ವೇಳಾಪಟ್ಟಿ",
    today_subtitle: "ರೋಗಿಯ ಕೀಪ್ಯಾಡ್ ಫೋನ್‌ಗೆ ಕಳುಹಿಸಿದ ಎಚ್ಚರಿಕೆಗಳನ್ನು ನೋಡಿ, ಏಜೆಂಟ್ ಕರೆ ಮಾಡಿ ಅಥವಾ ಉತ್ತರ ದಾಖಲಿಸಿ.",
    call_patient: "ರೋಗಿಗೆ ಕರೆ",
    agent_call_btn: "ಏಜೆಂಟ್ ಕರೆ ಮತ್ತು ಎಚ್ಚರಿಕೆ",
    sync_tg_btn: "ಟೆಲಿಗ್ರಾಮ್ ಉತ್ತರ ಸಿಂಕ್",
    voice_cmd: "ಧ್ವನಿ ಆಜ್ಞೆ",
    refresh: "ರಿಫ್ರೆಶ್",
    undo: "ರದ್ದುಮಾಡಿ (Undo)",
    sos_btn: "SOS",
    sos_emergency: "ತುರ್ತು SOS",
    dashboard_title: "ಕೇರ್‌ಗಿವರ್ ಡ್ಯಾಶ್‌ಬೋರ್ಡ್",
    setup_title: "ನಿವಾರಣ್ ಒಮ್ಮೆ ಸೆಟಪ್ ಮಾಡಿ. ಪ್ರತಿದಿನ ಫೋನ್‌ಗೆ ನೆನಪಿಸುತ್ತೇವೆ.",
    upload_title: "ಪ್ರಿಸ್ಕ್ರಿಪ್ಷನ್ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ",
    refills_title: "ಔಷಧಿ ರೀಫಿಲ್ ಮತ್ತು ಕೇರ್‌ಟೇಕರ್ ಎಚ್ಚರಿಕೆ",
    notify_caretaker: "ಕೇರ್‌ಟೇಕರ್‌ಗೆ ತಿಳಿಸಿ",
    notify_all_caretaker: "ಕೇರ್‌ಟೇಕರ್‌ಗೆ ರೀಫಿಲ್ ಸಂದೇಶ ಕಳುಹಿಸಿ",
    storage_title: "ಔಷಧಿ ಸಂಗ್ರಹ ಸಾಮರ್ಥ್ಯ ಮತ್ತು ನೇರ ಆರ್ಡರ್",
    refill_title: "ರೀಫಿಲ್ ಮತ್ತು 2–3 ದಿನಗಳ ಆರ್ಡರ್ ಎಚ್ಚರಿಕೆ",
    mobile_alerts_title: "ಮೊಬೈಲ್ ಫೋನ್ ಎಚ್ಚರಿಕೆಗಳು (SMS)",
    send_test_sms: "ಪರೀಕ್ಷಾ ಮೊಬೈಲ್ ಎಚ್ಚರಿಕೆ ಕಳುಹಿಸಿ",
    order_1mg: "1mg ಆರ್ಡರ್",
    order_pharmeasy: "PharmEasy ಆರ್ಡರ್",
    mark_ordered: "ಆರ್ಡರ್ ಮಾಡಲಾಗಿದೆ",
    restock_30: "+30 ರೀಸ್ಟಾಕ್",
    chat_title: "ಡಾ. ಗಿಗಲ್‌ಪಿಲ್",
    chat_subtitle: "ತಮಾಷೆಯ ನಿವಾರಣ್ ಗೆಳೆಯ (ನಿಜವಾದ ವೈದ್ಯರಲ್ಲ!)",
    chat_placeholder: "ಪ್ರಶ್ನೆ ಕೇಳಿ ಅಥವಾ ಜೋಕ್ ಕೇಳಿ...",
    login_title: "ನಿವಾರಣ್ ಲಾಗಿನ್",
    login_subtitle: "ಹಿರಿಯರ ಔಷಧಿ, ಕೀಪ್ಯಾಡ್ ಕರೆ, ಸ್ಟಾಕ್ ಎಚ್ಚರಿಕೆ ಮತ್ತು SOS ಒಂದೇ ಕಡೆ ನಿರ್ವಹಿಸಿ.",
    demo_login: "1-ಕ್ಲಿಕ್ ಡೆಮೋ ಲಾಗಿನ್",
    disclaimer: "ಇದು ವೈದ್ಯರಿಗೆ ಬದಲಿಯಲ್ಲ.",
  },
  ta: {
    nav_setup: "அமைப்பு",
    nav_upload: "சீட்டு பதிவேற்றம்",
    nav_today: "இன்றைய மருந்து",
    nav_dashboard: "பராமரிப்பாளர்",
    nav_refills: "ரீஃபில்",
    logout: "வெளியேறு",
    today_title: "இன்றைய மருந்து அட்டவணை",
    today_subtitle: "கீபேட் போனுக்கு அனுப்பிய நினைவூட்டல்களைப் பார்க்கவும், ஏஜென்ட் அழைப்பு செய்யவும்.",
    call_patient: "நோயாளியை அழை",
    agent_call_btn: "ஏஜென்ட் அழைப்பு & தகவல்",
    sync_tg_btn: "டெலிகிராம் பதில் சரிபார்",
    voice_cmd: "குரல் கட்டளை",
    refresh: "புதுப்பி",
    undo: "செயல்தவிர் (Undo)",
    sos_btn: "SOS",
    sos_emergency: "அவசர SOS",
    dashboard_title: "பராமரிப்பாளர் முகப்பு",
    setup_title: "நிவாரண் ஒருமுறை அமைக்கவும். தினமும் போனில் நினைவூட்டுவோம்.",
    upload_title: "மருந்துச் சீட்டைப் பதிவேற்றவும்",
    refills_title: "மருந்து ரீஃபில் & பராமரிப்பாளர் எச்சரிக்கை",
    notify_caretaker: "பராமரிப்பாளருக்கு அனுப்பு",
    notify_all_caretaker: "ரீஃபில் எச்சரிக்கை அனுப்பு",
    storage_title: "மருந்து இருப்பு & நேரடி ஆர்டர்",
    refill_title: "2–3 நாள் ஆர்டர் எச்சரிக்கை",
    mobile_alerts_title: "மொபைல் போன் எச்சரிக்கைகள் (SMS)",
    send_test_sms: "சோதனை மொபைல் எச்சரிக்கை அனுப்பு",
    order_1mg: "1mg ஆர்டர்",
    order_pharmeasy: "PharmEasy ஆர்டர்",
    mark_ordered: "ஆர்டர் செய்தது",
    restock_30: "+30 சேர்",
    chat_title: "டாக்டர் கிகிள்பில்",
    chat_subtitle: "நகைச்சுவை உதவியாளர் (மருத்துவர் அல்ல!)",
    chat_placeholder: "கேள்வி அல்லது ஜோக் கேட்கவும்...",
    login_title: "நிவாரண் உள்நுழைவு",
    login_subtitle: "முதியோர் மருந்து, அழைப்புகள், இருப்பு மற்றும் SOS அனைத்தையும் நிர்வகிக்கவும்.",
    demo_login: "1-கிளிக் டெமோ உள்நுழைவு",
    disclaimer: "மருத்துவருக்கு மாற்றல்ல.",
  },
};

const UI_LANG_KEY = "careloop_ui_lang";

const I18nContext = createContext({
  uiLang: "en",
  setUiLang: () => {},
  t: (key) => TRANSLATIONS.en[key] || key,
});

export function I18nProvider({ children }) {
  const [uiLang, setUiLangState] = useState(() => {
    try {
      const saved = typeof window !== "undefined" && window.localStorage?.getItem(UI_LANG_KEY);
      return saved && TRANSLATIONS[saved] ? saved : "en";
    } catch {
      return "en";
    }
  });

  function setUiLang(next) {
    const code = TRANSLATIONS[next] ? next : "en";
    setUiLangState(code);
    try {
      window.localStorage?.setItem(UI_LANG_KEY, code);
    } catch {
      // ignore storage errors
    }
  }

  function t(key) {
    return TRANSLATIONS[uiLang]?.[key] || TRANSLATIONS.en[key] || key;
  }

  return createElement(
    I18nContext.Provider,
    { value: { uiLang, setUiLang, t } },
    children
  );
}

export function useI18n() {
  return useContext(I18nContext);
}
