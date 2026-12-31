export type Lang = 'en' | 'hi';

const copy = {
  en: {
    title: 'ClinicAI Admin', subtitle: 'Voice Agent & Appointment Control',
    overview: 'Overview', live: 'Live Calls', appointments: 'Appointments',
    patients: 'Patient Lookup', calls: 'Call Logs', handoffs: 'Handoff Queue',
    analytics: 'Analytics', settings: 'Settings',
    totalCalls: 'Total Calls', bookings: 'Bookings', handoffsCount: 'Handoffs',
    cost: 'LLM + Telephony Cost', confirmed: 'Confirmed', cancelled: 'Cancelled',
    tokens: 'Tokens (in / out)', languageMix: 'Language Mix',
    searchPhone: 'Search by patient phone', search: 'Search',
    patient: 'Patient', noHistory: 'No history found for this number.',
    callHistory: 'Call History', appointmentHistory: 'Appointment History', changeTrail: 'Change Trail',
    doctor: 'Doctor', time: 'Time', status: 'Status', outcome: 'Outcome',
    duration: 'Duration (s)', intent: 'Intent', language: 'Language',
    save: 'Save Config', agentName: 'Agent Name', slotMinutes: 'Slot Minutes',
    fallback: 'Human Fallback Number', clinicName: 'Clinic', refresh: 'Refresh',
    loading: 'Loading…', error: 'Error', noData: 'No records yet.',
    listen: 'Listen / Take over (placeholder)',
    apiToken: 'Staff / Admin API Token', saveToken: 'Save Token',
  },
  hi: {
    title: 'ClinicAI एडमिन', subtitle: 'वॉइस एजेंट और अपॉइंटमेंट नियंत्रण',
    overview: 'सारांश', live: 'लाइव कॉल', appointments: 'अपॉइंटमेंट',
    patients: 'मरीज़ खोजें', calls: 'कॉल लॉग', handoffs: 'हैंडऑफ़ कतार',
    analytics: 'विश्लेषण', settings: 'सेटिंग्स',
    totalCalls: 'कुल कॉल', bookings: 'बुकिंग', handoffsCount: 'हैंडऑफ़',
    cost: 'लागत', confirmed: 'कन्फर्म', cancelled: 'रद्द',
    tokens: 'टोकन (इन / आउट)', languageMix: 'भाषा अनुपात',
    searchPhone: 'मरीज़ का फ़ोन नंबर खोजें', search: 'खोजें',
    patient: 'मरीज़', noHistory: 'इस नंबर का कोई इतिहास नहीं मिला।',
    callHistory: 'कॉल इतिहास', appointmentHistory: 'अपॉइंटमेंट इतिहास', changeTrail: 'बदलाव इतिहास',
    doctor: 'डॉक्टर', time: 'समय', status: 'स्थिति', outcome: 'परिणाम',
    duration: 'अवधि (सेकंड)', intent: 'उद्देश्य', language: 'भाषा',
    save: 'सेटिंग सहेजें', agentName: 'एजेंट का नाम', slotMinutes: 'स्लॉट मिनट',
    fallback: 'मानव सहायता नंबर', clinicName: 'क्लिनिक', refresh: 'रिफ़्रेश',
    loading: 'लोड हो रहा है…', error: 'त्रुटि', noData: 'अभी कोई रिकॉर्ड नहीं।',
    listen: 'सुनें / कॉल लें (प्लेसहोल्डर)',
    apiToken: 'स्टाफ़ / एडमिन एपीआई टोकन', saveToken: 'टोकन सहेजें',
  },
} as const;

export function t(lang: Lang, key: keyof typeof copy.en): string {
  return copy[lang][key];
}
