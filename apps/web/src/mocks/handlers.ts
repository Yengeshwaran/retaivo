import { http, HttpResponse } from 'msw'
import customerBalance from '../../../../contracts/examples/customer-balance.json'
import customerAmbiguity from '../../../../contracts/examples/customer-ambiguity.json'
import voiceSession from '../../../../contracts/examples/voice-session.json'

export const handlers = [
  http.get('/api/v1/config', () =>
    HttpResponse.json({
      demo_mode: true,
      providers: { stt: false, tts: false, llm: false },
      languages: ['en', 'hi', 'ta', 'te', 'kn'],
      version: '0.1.0',
    }),
  ),
  http.post('/voice/sessions', () => HttpResponse.json(voiceSession, { status: 201 })),
  http.get('/api/v1/customers/balance', () => HttpResponse.json(customerBalance)),
  http.get('/api/v1/customers/ramesh/balance', () =>
    HttpResponse.json(customerAmbiguity, { status: 409 }),
  ),
]
