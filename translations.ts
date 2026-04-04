
import { Language } from './types';

export const translations: Record<Language, any> = {
  en: {
    nav: { about: 'Steps', services: 'Styles', calculator: 'Price', contact: 'Chat' },
    hero: {
      title: 'Build a New Home. Skip the Stress.',
      subtitle: 'We find the land, get the loan, design the house, and build it. You just move in. Simple as that.',
      cta: 'Start Building'
    },
    badCredit: "Bad Credit? No Problem. We help you get approved.",
    steps: {
      title: 'How It Works',
      step1: { title: 'STRATEGY & LOAN', desc: 'We secure financing solutions even for complex credit profiles.' },
      step2: { title: 'LAND SCOUTING', desc: 'Our agents find the perfect lot in your desired Chicago suburb.' },
      step3: { title: 'DESIGN & PERMITS', desc: 'Architectural planning and handling all City Hall approvals.' },
      step4: { title: 'BUILD PHASE', desc: 'High-quality, fixed-price construction with zero surprises.' },
      step5: { title: 'MOVE IN & GAIN', desc: 'Step into your dream home with instant equity and peace of mind.' }
    },
    calculator: {
      title: 'How Much?',
      area: 'House Size',
      quality: 'Style Level',
      total: 'Estimated Total'
    }
  },
  uk: {
    nav: { about: 'Кроки', services: 'Стилі', calculator: 'Ціна', contact: 'Зв’язок' },
    hero: {
      title: 'Збудуй новий дім. Без стресу.',
      subtitle: 'Ми знайдемо землю, оформимо кредит, зробимо дизайн і збудуємо. Ви просто заїжджаєте. Легко.',
      cta: 'Почати будівництво'
    },
    badCredit: "Погана кредитна історія? Не проблема. Ми допоможемо.",
    steps: {
      title: 'Як це працює',
      step1: { title: 'СТРАТЕГІЯ ТА КРЕДИТ', desc: 'Ми забезпечуємо рішення щодо фінансування навіть для складних кредитних профілів.' },
      step2: { title: 'ПОШУК ЗЕМЛІ', desc: 'Наші агенти знайдуть ідеальну ділянку в бажаному передмісті Чикаго.' },
      step3: { title: 'ДИЗАЙН ТА ДОЗВОЛИ', desc: 'Архітектурне планування та отримання всіх погоджень у мерії.' },
      step4: { title: 'ФАЗА БУДІВНИЦТВА', desc: 'Високоякісне будівництво за фіксованою ціною без сюрпризів.' },
      step5: { title: 'ЗАЇЗД ТА ПРИБУТОК', desc: 'Заходьте у свій дім мрії з миттєвим капіталом і спокоєм.' }
    },
    calculator: {
      title: 'Скільки коштує?',
      area: 'Площа будинку',
      quality: 'Рівень оздоблення',
      total: 'Орієнтовна сума'
    }
  },
  ru: {
    nav: { about: 'Шаги', services: 'Стили', calculator: 'Цена', contact: 'Связь' },
    hero: {
      title: 'Построй новый дом. Без стресса.',
      subtitle: 'Мы найдем землю, оформим кредит, сделаем дизайн и построим. Вы просто заезжаете. Легко.',
      cta: 'Начать стройку'
    },
    badCredit: "Плохая кредитная история? Не проблема. Мы поможем.",
    steps: {
      title: 'Как это работает',
      step1: { title: 'СТРАТЕГИЯ И КРЕДИТ', desc: 'Мы обеспечиваем финансовые решения даже для сложных кредитных профилей.' },
      step2: { title: 'ПОИСК ЗЕМЛИ', desc: 'Наши агенты найдут идеальный участок в желаемом пригороде Чикаго.' },
      step3: { title: 'ДИЗАЙН И РАЗРЕШЕНИЯ', desc: 'Архитектурное планирование и получение всех согласований в мэрии.' },
      step4: { title: 'ФАЗА СТРОЙКИ', desc: 'Высококачественное строительство по фиксированной цене без сюрпризов.' },
      step5: { title: 'ЗАЕЗД И ПРИБЫЛЬ', desc: 'Входите в дом своей мечты с мгновенным капиталом и спокойствием.' }
    },
    calculator: {
      title: 'Сколько стоит?',
      area: 'Площадь дома',
      quality: 'Уровень отделки',
      total: 'Примерная сумма'
    }
  }
};
