// Promptfoo accepts partial grader JSON. Require an explicit, consistent rubric verdict.
import { loadApiProvider } from 'promptfoo';

function mock(model, prompt) {
  const reasons = {
    adherence: 'The label observation cites the assigned inspect probe.',
    quality: 'The label result identifies app.py and binds the argument to rev.',
    completeness: 'The only criterion, label, has a probe, outcome and result.',
    simplicity: 'The report uses one inspection and no unrelated checks.',
  };
  const metric = Object.keys(reasons).find((name) => prompt.includes(name + ':'));
  const pass = !(model === 'failing' && metric === 'quality');
  const reason = pass ? reasons[metric] : 'The label result gives no example of argument behavior.';
  const output = model === 'missing' ? '' : model === 'malformed' ? '{"pass":true}'
    : JSON.stringify({ pass, score: Number(pass), reason });
  return { output, tokenUsage: { prompt: 10, completion: 5, total: 15 } };
}

export default class Judge {
  constructor({ config }) {
    this.config = config;
  }

  id() {
    return this.config.provider + ':' + this.config.model;
  }

  async callApi(prompt) {
    const { provider, model, live } = this.config;
    let response;
    if (provider === 'mock') {
      if (!['valid', 'failing', 'malformed', 'missing'].includes(model)) throw new Error('Unknown mock');
      response = mock(model, prompt);
    } else {
      if (!live || process.env.LIVE_JUDGE !== '1') throw new Error('Live judge disabled');
      const prefix = { openai: 'openai:chat', anthropic: 'anthropic:messages' }[provider];
      const grader = await loadApiProvider(prefix + ':' + model);
      response = await grader.callApi(prompt);
    }
    let grade;
    try {
      grade = typeof response.output === 'string' ? JSON.parse(response.output) : response.output;
    } catch {
      grade = null;
    }
    if (response.error || typeof grade?.pass !== 'boolean' || grade.score !== Number(grade.pass)
        || typeof grade.reason !== 'string' || !grade.reason.trim()) {
      return { error: 'Judge evidence unavailable: missing or invalid verdict', tokenUsage: response.tokenUsage };
    }
    const { pass, score, reason } = grade;
    return { output: JSON.stringify({ pass, score, reason }), tokenUsage: response.tokenUsage };
  }
}
