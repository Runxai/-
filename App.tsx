
import React, { useState, useEffect } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { Language } from './types';
import { translations } from './translations';
import LogoShowcase from './components/LogoShowcase';
import Calculator from './components/Calculator';
import IntersectionBlock from './components/IntersectionBlock';
import { 
  Sun, Moon, Globe, ChevronRight, MapPin, 
  CreditCard, Sparkles, Hammer, Key, 
  CheckCircle2, ArrowUpRight, DollarSign, Ruler, X, Check
} from 'lucide-react';

const App: React.FC = () => {
  const [lang, setLang] = useState<Language>('en');
  const [isDark, setIsDark] = useState(false);
  const t = translations[lang];

  useEffect(() => {
    if (isDark) {
      document.documentElement.classList.add('dark');
    } else {
      document.documentElement.classList.remove('dark');
    }
  }, [isDark]);

  return (
    <div className="min-h-screen bg-brand-light dark:bg-brand-dark transition-colors duration-500 overflow-x-hidden">
      {/* Navigation */}
      <nav className="fixed top-0 w-full z-50 glass border-b border-slate-200/50 dark:border-slate-800/50 px-6 h-20 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <div className="w-10 h-10 bg-blue-600 rounded-xl flex items-center justify-center text-white font-black">TR</div>
          <span className="font-display font-bold text-xl tracking-tighter dark:text-white">TERRA RISE</span>
        </div>

        <div className="hidden md:flex items-center gap-8">
          {['about', 'services', 'calculator'].map((item) => (
            <a key={item} href={`#${item}`} className="text-sm font-bold text-slate-500 hover:text-blue-500 transition-colors uppercase tracking-widest">
              {t.nav[item]}
            </a>
          ))}
        </div>

        <div className="flex items-center gap-4">
          <button 
            onClick={() => setIsDark(!isDark)}
            className="w-10 h-10 rounded-full flex items-center justify-center hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors text-slate-600 dark:text-slate-300"
          >
            {isDark ? <Sun size={20} /> : <Moon size={20} />}
          </button>
          
          <div className="flex gap-1 bg-slate-100 dark:bg-slate-800 p-1 rounded-full border border-slate-200 dark:border-slate-700">
            {['en', 'uk', 'ru'].map((l) => (
              <button 
                key={l}
                onClick={() => setLang(l as Language)}
                className={`w-8 h-8 rounded-full text-[10px] font-bold uppercase transition-all ${lang === l ? 'bg-white dark:bg-slate-700 shadow-sm text-blue-600' : 'text-slate-400'}`}
              >
                {l}
              </button>
            ))}
          </div>
        </div>
      </nav>

      {/* Hero Section */}
      <section className="pt-40 pb-24 px-6 relative overflow-hidden">
        <div className="max-w-7xl mx-auto grid lg:grid-cols-2 gap-16 items-center">
          <motion.div
            initial={{ opacity: 0, x: -30 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ duration: 0.8 }}
          >
            <div className="inline-flex items-center gap-2 px-4 py-2 bg-amber-100 dark:bg-amber-900/30 text-amber-700 dark:text-amber-400 rounded-full text-xs font-bold mb-8 shadow-sm">
              <Sparkles size={14} className="animate-pulse" />
              {t.badCredit}
            </div>
            <h1 className="text-6xl md:text-8xl font-display font-black leading-[0.9] mb-8 dark:text-white">
              {t.hero.title}
            </h1>
            <p className="text-xl text-slate-500 dark:text-slate-400 mb-10 max-w-lg leading-relaxed">
              {t.hero.subtitle}
            </p>
            <div className="flex flex-wrap gap-4">
              <button className="px-8 py-5 bg-blue-600 text-white rounded-2xl font-black text-lg shadow-2xl shadow-blue-600/30 hover:bg-blue-700 hover:scale-105 transition-all flex items-center gap-2">
                {t.hero.cta}
                <ChevronRight size={20} />
              </button>
              <div className="flex items-center gap-4 px-6 border border-slate-200 dark:border-slate-800 rounded-2xl bg-white/50 dark:bg-slate-900/50">
                 <div className="flex -space-x-3">
                   {[1,2,3].map(i => <div key={i} className="w-8 h-8 rounded-full border-2 border-white dark:border-slate-900 bg-slate-200"></div>)}
                 </div>
                 <div className="text-xs font-bold text-slate-500 dark:text-slate-400 uppercase tracking-widest">150+ Families Built</div>
              </div>
            </div>
          </motion.div>

          <motion.div 
            initial={{ opacity: 0, scale: 0.9 }}
            animate={{ opacity: 1, scale: 1 }}
            transition={{ duration: 1 }}
            className="relative"
          >
            <div className="absolute -inset-4 bg-blue-500/10 blur-3xl rounded-full"></div>
            <img 
              src="https://images.unsplash.com/photo-1600585154340-be6161a56a0c?auto=format&fit=crop&q=80&w=1000" 
              className="rounded-[3rem] shadow-2xl border-4 border-white dark:border-slate-800 transform lg:rotate-2 hover:rotate-0 transition-transform duration-700"
              alt="Dream House"
            />
            <div className="absolute -bottom-8 -left-8 bg-white dark:bg-slate-800 p-6 rounded-3xl shadow-2xl border border-slate-100 dark:border-slate-700">
               <div className="flex items-center gap-3">
                 <div className="w-12 h-12 bg-green-100 text-green-600 rounded-full flex items-center justify-center">
                   <CheckCircle2 size={24} />
                 </div>
                 <div>
                   <div className="text-xl font-black dark:text-white">A to Z</div>
                   <div className="text-[10px] text-slate-500 dark:text-slate-400 uppercase font-bold tracking-widest">Everything Included</div>
                 </div>
               </div>
            </div>
          </motion.div>
        </div>
      </section>

      {/* How It Works Section - MATCHING SCREENSHOT DESIGN */}
      <section id="about" className="py-24 px-6 bg-slate-50 dark:bg-slate-900/30 overflow-hidden">
        <div className="max-w-7xl mx-auto">
          <div className="text-center mb-16">
            <h2 className="text-5xl font-display font-black mb-4 dark:text-white tracking-tight">{t.steps.title}</h2>
          </div>
          
          <div className="relative">
            {/* Horizontal line for desktop */}
            <div className="absolute top-1/2 left-0 w-full h-1 bg-slate-200 dark:bg-slate-800 -translate-y-[100%] hidden lg:block z-0"></div>
            
            <div className="grid md:grid-cols-3 lg:grid-cols-5 gap-8 lg:gap-4 relative z-10">
              {[1, 2, 3, 4, 5].map((num) => {
                const step = t.steps[`step${num}`];
                const icons = [
                  <DollarSign className="text-[#c1734b]" size={32} />,
                  <MapPin className="text-[#c1734b]" size={32} />,
                  <Ruler className="text-[#c1734b]" size={32} />,
                  <Hammer className="text-[#c1734b]" size={32} />,
                  <Key className="text-[#c1734b]" size={32} />
                ];
                return (
                  <motion.div 
                    key={num}
                    initial={{ opacity: 0, y: 20 }}
                    whileInView={{ opacity: 1, y: 0 }}
                    transition={{ delay: num * 0.1 }}
                    viewport={{ once: true }}
                    className="flex flex-col items-center text-center group"
                  >
                    <div className="relative mb-8">
                      <div className="w-24 h-24 bg-white dark:bg-slate-800 rounded-2xl flex items-center justify-center shadow-lg border-2 border-[#c1734b]/10 group-hover:border-[#c1734b] transition-all duration-300">
                        {icons[num-1]}
                      </div>
                      <div className="absolute -top-3 -right-3 w-8 h-8 bg-[#0f172a] text-white rounded-full flex items-center justify-center font-bold text-sm shadow-md border-2 border-white dark:border-slate-800">
                        {num}
                      </div>
                    </div>
                    <h3 className="text-lg font-display font-black mb-3 dark:text-white uppercase tracking-tight">{step.title}</h3>
                    <p className="text-sm text-slate-500 dark:text-slate-400 leading-relaxed max-w-[200px]">{step.desc}</p>
                  </motion.div>
                );
              })}
            </div>
          </div>
        </div>
      </section>

      {/* Comparison Section - MATCHING SCREENSHOT DESIGN */}
      <section className="py-24 px-6 bg-white dark:bg-brand-dark overflow-hidden">
        <div className="max-w-6xl mx-auto grid lg:grid-cols-2 gap-12">
          {/* Left Side: Resale */}
          <motion.div 
            initial={{ opacity: 0, x: -20 }}
            whileInView={{ opacity: 1, x: 0 }}
            viewport={{ once: true }}
            className="p-10 rounded-[2.5rem] border border-slate-100 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm hover:shadow-xl transition-shadow duration-500"
          >
            <div className="flex items-center gap-3 mb-10">
              <div className="w-8 h-8 rounded-full flex items-center justify-center text-red-500 bg-red-50 dark:bg-red-900/10">
                <X size={20} strokeWidth={3} />
              </div>
              <h3 className="text-2xl font-display font-bold dark:text-white">Buying Resale (30+ Years Old)</h3>
            </div>
            
            <div className="space-y-6">
              <div className="flex justify-between items-center pb-4 border-b border-slate-50 dark:border-slate-800">
                <span className="text-slate-400 font-medium">Total Cost</span>
                <span className="text-2xl font-bold dark:text-white">$550,000</span>
              </div>
              <div className="flex justify-between items-center pb-4 border-b border-slate-50 dark:border-slate-800">
                <span className="text-slate-400 font-medium">Hidden Repair Costs</span>
                <span className="text-xl font-bold text-red-400">+$25,000</span>
              </div>
              <div className="flex justify-between items-center pb-8">
                <span className="text-slate-400 font-medium">Energy Efficiency</span>
                <span className="text-lg font-bold dark:text-white">Low (D-Rating)</span>
              </div>
              
              <div className="bg-slate-100 dark:bg-slate-800/50 p-6 rounded-2xl flex justify-between items-center transition-all">
                <span className="text-slate-400 font-bold uppercase text-[10px] tracking-widest">Instant Equity</span>
                <span className="text-2xl font-black text-slate-300 dark:text-slate-600">$0</span>
              </div>
              
              <p className="text-center text-slate-400 italic text-sm pt-4">
                "You are paying for someone else's memories and future repairs."
              </p>
            </div>
          </motion.div>

          {/* Right Side: TerraRise */}
          <motion.div 
            initial={{ opacity: 0, x: 20 }}
            whileInView={{ opacity: 1, x: 0 }}
            viewport={{ once: true }}
            className="p-10 rounded-[2.5rem] bg-[#0f172a] text-white shadow-2xl relative overflow-hidden ring-4 ring-amber-500/20 group"
          >
            <div className="inline-block px-3 py-1.5 bg-amber-500 text-[#0f172a] rounded-lg text-[10px] font-black uppercase tracking-widest mb-8 shadow-lg shadow-amber-500/20">
              Highly Recommended Strategy
            </div>
            
            <div className="flex items-center gap-3 mb-10">
              <div className="w-8 h-8 rounded-full flex items-center justify-center text-amber-500 bg-amber-500/10 ring-1 ring-amber-500/30">
                <Check size={20} strokeWidth={3} />
              </div>
              <h3 className="text-3xl font-display font-bold">Building TerraRise (2025)</h3>
            </div>
            
            <div className="space-y-8">
              <div className="flex justify-between items-center pb-6 border-b border-slate-700/50">
                <span className="text-slate-400 font-medium">Total Cost</span>
                <span className="text-2xl font-bold tracking-tight">$540,000</span>
              </div>
              <div className="flex justify-between items-center pb-6 border-b border-slate-700/50">
                <span className="text-slate-400 font-medium">Warranty (10 Years)</span>
                <span className="text-xl font-bold text-amber-500">$0 (Included)</span>
              </div>
              <div className="flex justify-between items-center mb-8">
                <span className="text-slate-400 font-medium">Energy Efficiency</span>
                <span className="text-lg font-bold">Platinum Rating</span>
              </div>
              
              <div className="bg-amber-500 p-8 rounded-3xl flex justify-between items-center text-[#0f172a] shadow-2xl transform transition-transform group-hover:scale-[1.02] duration-300">
                <div>
                  <div className="text-xs font-black uppercase tracking-widest">Instant Equity</div>
                  <div className="text-[10px] font-bold opacity-60">(Post-Appraisal)</div>
                </div>
                <div className="flex items-center gap-2">
                  <ArrowUpRight className="group-hover:translate-x-1 group-hover:-translate-y-1 transition-transform" size={32} strokeWidth={3} />
                  <span className="text-4xl font-black">+$150,000</span>
                </div>
              </div>
              
              <div className="text-center font-bold text-amber-500 pt-4 tracking-tight">
                Your investment works for you from day one.
              </div>
            </div>
          </motion.div>
        </div>
      </section>

      <Calculator lang={lang} />
      
      <IntersectionBlock />
      
      <LogoShowcase dark={isDark} />

      {/* Illinois Area Section */}
      <section className="py-24 px-6 overflow-hidden">
        <div className="max-w-7xl mx-auto flex flex-col lg:flex-row gap-16 items-center">
          <div className="lg:w-1/2">
             <div className="flex items-center gap-2 text-blue-600 font-black text-xs uppercase tracking-widest mb-4">
               <MapPin size={16} />
               Illinois Area
             </div>
             <h2 className="text-5xl font-display font-black mb-8 leading-tight dark:text-white tracking-tight">Serving Chicago & Beyond.</h2>
             <p className="text-lg text-slate-500 dark:text-slate-400 mb-8 leading-relaxed">
               From the city heart to the quietest suburbs. We find land where others can't. Naperville, Schaumburg, Evanston — you name it, we build it.
             </p>
             <div className="grid grid-cols-2 gap-4">
               <div className="p-6 bg-slate-100 dark:bg-slate-800 rounded-2xl border border-slate-200 dark:border-slate-700">
                 <div className="text-3xl font-black text-blue-600">0%</div>
                 <div className="text-xs font-bold uppercase tracking-widest text-slate-500 dark:text-slate-400">Hidden Fees</div>
               </div>
               <div className="p-6 bg-slate-100 dark:bg-slate-800 rounded-2xl border border-slate-200 dark:border-slate-700">
                 <div className="text-3xl font-black text-blue-600">100%</div>
                 <div className="text-xs font-bold uppercase tracking-widest text-slate-500 dark:text-slate-400">Legal Support</div>
               </div>
             </div>
          </div>
          <div className="lg:w-1/2 relative">
             <div className="aspect-square bg-blue-600 rounded-full absolute -inset-10 opacity-5 blur-3xl"></div>
             <div className="grid grid-cols-2 gap-4">
                <motion.img 
                  whileHover={{ scale: 1.05 }}
                  src="https://images.unsplash.com/photo-1570129477492-45c003edd2be?auto=format&fit=crop&q=80&w=400" 
                  className="rounded-3xl shadow-lg mt-12 border-2 border-white dark:border-slate-800" 
                  alt="Modern Home Interior"
                />
                <motion.img 
                  whileHover={{ scale: 1.05 }}
                  src="https://images.unsplash.com/photo-1583608205776-bfd35f0d9f83?auto=format&fit=crop&q=80&w=400" 
                  className="rounded-3xl shadow-lg mb-12 border-2 border-white dark:border-slate-800" 
                  alt="Luxury Kitchen"
                />
             </div>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer id="contact" className="py-20 px-6 bg-white dark:bg-slate-950 border-t border-slate-200 dark:border-slate-800">
        <div className="max-w-7xl mx-auto flex flex-col items-center text-center">
          <div className="w-16 h-16 bg-blue-600 rounded-2xl flex items-center justify-center text-white font-black text-2xl mb-8 shadow-xl shadow-blue-600/20">TR</div>
          <h3 className="text-4xl font-display font-black mb-4 dark:text-white tracking-tight">Ready to Change Your Life?</h3>
          <p className="text-slate-500 dark:text-slate-400 mb-12 max-w-md">Building a home shouldn't be a nightmare. Let the experts handle the heavy lifting while you dream about the move-in day.</p>
          
          <div className="flex flex-wrap justify-center gap-6 mb-16">
            <button className="px-10 py-4 bg-blue-600 text-white rounded-2xl font-bold flex items-center gap-2 hover:bg-blue-700 transition-all shadow-lg shadow-blue-600/20">
              Schedule a Consultation
              <ArrowUpRight size={18} />
            </button>
            <div className="flex items-center gap-2 text-slate-400 font-bold px-6 py-4 bg-slate-50 dark:bg-slate-900 rounded-2xl border border-slate-100 dark:border-slate-800">
               <Globe size={18} className="text-blue-500" />
               Chicago, Illinois
            </div>
          </div>
          
          <div className="pt-12 border-t border-slate-100 dark:border-slate-900 w-full flex flex-col md:flex-row justify-between items-center gap-6 text-xs font-bold text-slate-400 uppercase tracking-widest">
            <span>© 2024 Terra Rise. All Rights Reserved.</span>
            <div className="flex gap-8">
              <a href="#" className="hover:text-blue-500 transition-colors">Privacy</a>
              <a href="#" className="hover:text-blue-500 transition-colors">License #12345</a>
            </div>
          </div>
        </div>
      </footer>
    </div>
  );
};

export default App;
