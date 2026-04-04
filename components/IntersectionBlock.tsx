
import React, { useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { Info } from 'lucide-react';

const IntersectionBlock: React.FC = () => {
  const [active, setActive] = useState<number | null>(null);

  const points = [
    { id: 1, x: '20%', y: '80%', title: 'Foundation', desc: 'Solid concrete. Lasts forever.' },
    { id: 2, x: '50%', y: '40%', title: 'Frame', desc: 'Steel and wood. Hurricane proof.' },
    { id: 3, x: '80%', y: '20%', title: 'Roof', desc: 'Smart tiles. Energy efficient.' },
  ];

  return (
    <section className="py-24 px-6 bg-blue-50 dark:bg-slate-900/50">
      <div className="max-w-5xl mx-auto">
        <div className="text-center mb-12">
          <h2 className="text-4xl font-display font-bold mb-4">What's Under the Paint?</h2>
          <p className="text-slate-500">Click the dots to see why our houses are the best in Chicago.</p>
        </div>

        <div className="relative aspect-video rounded-[2rem] overflow-hidden shadow-2xl border-4 border-white dark:border-slate-800">
          <img 
            src="https://images.unsplash.com/photo-1512917774080-9991f1c4c750?auto=format&fit=crop&q=80&w=1200" 
            alt="Build Quality" 
            className="w-full h-full object-cover grayscale brightness-50"
          />
          
          {points.map((p) => (
            <div key={p.id} className="absolute" style={{ left: p.x, top: p.y }}>
              <motion.button
                whileHover={{ scale: 1.2 }}
                onClick={() => setActive(active === p.id ? null : p.id)}
                className="w-8 h-8 bg-blue-500 rounded-full flex items-center justify-center text-white shadow-lg ring-4 ring-white/20"
              >
                <Info size={16} />
              </motion.button>
              
              <AnimatePresence>
                {active === p.id && (
                  <motion.div
                    initial={{ opacity: 0, scale: 0.8, y: 10 }}
                    animate={{ opacity: 1, scale: 1, y: 0 }}
                    exit={{ opacity: 0, scale: 0.8, y: 10 }}
                    className="absolute bottom-full left-1/2 -translate-x-1/2 mb-4 w-48 bg-white dark:bg-slate-800 p-4 rounded-xl shadow-2xl z-20 border border-slate-100 dark:border-slate-700"
                  >
                    <h4 className="font-bold text-blue-500 mb-1">{p.title}</h4>
                    <p className="text-xs text-slate-500">{p.desc}</p>
                    <div className="absolute top-full left-1/2 -translate-x-1/2 w-0 h-0 border-l-[8px] border-l-transparent border-r-[8px] border-r-transparent border-t-[8px] border-t-white dark:border-t-slate-800"></div>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
};

export default IntersectionBlock;
