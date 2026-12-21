import Reveal from './Reveal';
import FAQ from './faq.json';

// vite.config.ts puts the same questions in the page's structured data and its no-JavaScript text
export default function Faq() {
  return (
    <section className="section" id="faq">
      <Reveal className="section-head">
        <div className="eyebrow">FAQ</div>
        <h2>Questions teams ask first.</h2>
      </Reveal>
      <Reveal className="faq">
        {FAQ.map(f => (
          <details key={f.q}>
            <summary>{f.q}</summary>
            <p>{f.a}</p>
          </details>
        ))}
      </Reveal>
    </section>
  );
}
