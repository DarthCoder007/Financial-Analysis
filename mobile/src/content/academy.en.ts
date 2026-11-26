/**
 * English edition of the financial literacy guide. Same tracks, lessons, ids and quiz answers as the Turkish text in
 * `academy.ts`; keep the two in step. Numbers in examples are illustrations, not market data.
 */
import type { Track } from './academy';

export const ACADEMY_DISCLAIMER_EN =
  'This guide is for education only; it is not investment advice and does not recommend buying or selling any asset. The numbers in the examples were chosen to explain the topic and are not real market data. Base your investment decisions on your own research and on advice from licensed institutions.';

export const TRACKS_EN: readonly Track[] = [
  {
    id: 'stocks',
    label: 'Stock Analysis',
    title: 'How do you analyse a stock?',
    intro: 'Looking at a stock means reading several signs together, not a single number. Start with six basic ideas.',
    icon: 'chart',
    lessons: [
      {
        id: 'price',
        title: 'Price and daily change',
        summary: 'What do the price and the percentage on screen tell you?',
        points: [
          { term: 'Price', text: 'The price at which the stock last changed hands. It keeps changing while the exchange is open.' },
          { term: 'Daily change', text: "The percentage difference between today's price and the previous trading day's close." },
          { term: 'Delay', text: 'Free BIST data is usually 15 minutes delayed, so the price on screen may not be live.' },
        ],
        example: {
          title: 'Example',
          lines: ["Yesterday's close ₺100, current price ₺103.", 'Daily change: (103 − 100) ÷ 100 = +3%.'],
        },
        inApp: 'At the top of an asset page the price, the daily change and the data source (e.g. "15 min delayed") are shown together.',
      },
      {
        id: 'volume',
        title: 'Volume',
        summary: 'How much trading is behind a move?',
        points: [
          { term: 'Volume', text: 'The number of shares that change hands in a period. It shows how much participation a move has.' },
          {
            term: 'High volume',
            text: 'When a rise or fall comes with high volume, many buyers and sellers share the move.',
          },
          { term: 'Low volume', text: 'Sharp moves on little trading can reverse more easily; on their own they are not a strong sign.' },
        ],
        example: {
          title: 'Example',
          lines: [
            'A stock trades 2 million shares a day on average.',
            'Today the price rose 4% and volume reached 6 million: far more trading than usual came with the rise.',
          ],
        },
        inApp: 'The bars right under the price chart are volume; tap a bar to see that day’s volume.',
      },
      {
        id: 'levels',
        title: 'Support and resistance',
        summary: 'Zones where the price paused in the past',
        points: [
          { term: 'Support', text: 'A price zone where a falling price stopped in the past and buyers stepped in.' },
          { term: 'Resistance', text: 'A zone where a rising price stopped in the past and sellers stepped in.' },
          {
            term: 'Breakout',
            text: 'These zones are not exact lines. Once crossed for good they can swap roles: a broken resistance can later act as support.',
          },
        ],
        example: {
          title: 'Example',
          lines: [
            'In recent months the stock stopped falling three times around ₺48–50: that zone is a support.',
            'If the price closes below this zone for days, the support counts as broken.',
          ],
        },
        inApp: 'Badges such as "Support Retest" and "Resistance Breakout" on the analysis card describe these behaviours.',
      },
      {
        id: 'multiples',
        title: 'P/E and P/B multiples',
        summary: "Comparing a company's price with its earnings and equity",
        points: [
          {
            term: 'P/E (Price/Earnings)',
            text: "Market cap ÷ annual net profit. If profit stayed the same, it shows how many years of profit today's price would take to cover.",
          },
          {
            term: 'P/B (Price/Book)',
            text: 'Market cap ÷ equity. Below 1 means the market prices the company below the equity on its books.',
          },
          {
            term: 'How to compare',
            text: 'Multiples alone do not say "cheap" or "expensive"; they are compared with companies in the same sector and with the company’s own history. For a loss-making company P/E loses its meaning.',
          },
        ],
        example: {
          title: 'Example',
          lines: ['Market cap ₺10 billion, annual net profit ₺1 billion → P/E = 10.', 'Equity ₺5 billion → P/B = 10 ÷ 5 = 2.'],
        },
        inApp: 'The "Key figures" section of an asset page shows P/E, P/B and market cap.',
      },
      {
        id: 'oscillators',
        title: 'RSI and MACD',
        summary: 'Two indicators of speed and momentum',
        points: [
          {
            term: 'RSI (0–100)',
            text: 'Measures the strength of rises against falls over the last 14 days. Above 70 counts as "overbought", below 30 as "oversold".',
          },
          {
            term: 'Careful',
            text: 'Overbought says the price rose fast in a short time; it does not mean it will fall. In strong trends RSI can stay above 70 for a long time.',
          },
          {
            term: 'MACD',
            text: 'The difference between the 12- and 26-day averages. Crossing above its 9-day signal line shows momentum rising; crossing below shows it fading.',
          },
        ],
        inApp: 'Open the "RSI" and "MACD" panels on an asset page to see them under the chart. Both are calculated from past prices.',
      },
      {
        id: 'kap',
        title: 'Reading KAP disclosures',
        summary: 'The company’s official announcements',
        points: [
          {
            term: 'KAP',
            text: 'The Public Disclosure Platform of Türkiye. Listed companies must report anything that may move the price here.',
          },
          {
            term: 'Common types',
            text: 'Material event disclosures (new business, lawsuits, investments), financial reports (quarterly results), dividends and capital increases.',
          },
          {
            term: 'Bonus and rights issues',
            text: 'In a bonus issue no new money enters the company: the share count rises and the price is adjusted by the same ratio. In a rights issue new money is raised from shareholders.',
          },
        ],
        example: {
          title: 'Tip',
          lines: ['Read the disclosure itself rather than the headline: the amount, the term and the counterparty are usually there.'],
        },
        inApp: 'KAP disclosures are marked in the news feed of an asset page; important ones also appear in the "Breaking" band on the watchlist.',
      },
    ],
    quiz: {
      question: 'A stock has a P/E of 8 while its sector averages 15. What does this alone tell you?',
      options: [
        'The stock is definitely cheap and will rise.',
        'The market prices this company’s profit lower than the sector; the reason needs looking into.',
        'The company is making a loss.',
      ],
      answer: 1,
      explanation: 'A low P/E is a question, not an answer: it may reflect expected lower profits, debt or a one-off gain.',
    },
  },
  {
    id: 'funds',
    label: 'Choosing Funds',
    title: 'How do you choose a mutual fund (TEFAS)?',
    intro: 'A fund’s name does not tell you everything. Look at what it invests in, how much it swings and what it is compared with.',
    icon: 'layers',
    lessons: [
      {
        id: 'what',
        title: 'What is a mutual fund?',
        summary: 'A shared basket of many investors',
        points: [
          {
            term: 'Shared basket',
            text: 'Money from many investors is pooled and managed by a portfolio manager under the rules in the fund’s prospectus.',
          },
          { term: 'One price', text: 'A fund’s price is published once a day; it does not change during the day.' },
          { term: 'Fees', text: 'The management fee is already reflected in the fund price; it is not paid separately but lowers the return.' },
        ],
        inApp: 'A fund page says "TEFAS · One price a day" and its chart has no 1-day range.',
      },
      {
        id: 'allocation',
        title: 'Asset allocation',
        summary: 'What does the fund invest in?',
        points: [
          { term: 'Allocation', text: 'The shares of stocks, government bonds, deposits and repo, gold, foreign stocks and similar items.' },
          {
            term: 'Why it matters',
            text: 'Two funds with similar names can invest in very different things. The allocation, more than the name, decides how a fund behaves.',
          },
        ],
        example: {
          title: 'Example',
          lines: ['A fund with 80% stocks and 20% deposits swings more, together with the stock market.', 'A fund with 90% short-term deposits and repo moves far more calmly.'],
        },
        inApp: 'Open the "Allocation and fund profile" section on a fund page.',
      },
      {
        id: 'risk',
        title: 'Risk score (1–7)',
        summary: 'How much does the price swing?',
        points: [
          { term: 'Scale', text: 'Calculated from the fund’s past price swings: 1 is the calmest, 7 the most volatile.' },
          {
            term: 'Misreading',
            text: 'A high risk score does not promise a higher return; it also shows the value can fall sharply in a short time.',
          },
          { term: 'Time horizon', text: 'For someone who needs the money soon, large swings are a bigger problem.' },
        ],
        inApp: 'In the fund profile the risk score is shown on a 7-step bar.',
      },
      {
        id: 'benchmark',
        title: 'Comparing with the dollar and BIST 100',
        summary: 'Good compared with what?',
        points: [
          { term: 'Benchmark', text: 'Putting the fund’s return next to the dollar and BIST 100 over the same period shows what the return means.' },
          { term: 'The past', text: 'Past returns are no guide to future returns.' },
        ],
        example: {
          title: 'Example',
          lines: ['Over one year the fund returned 35%, the dollar 25% and BIST 100 45%.', 'The fund beat the dollar but trailed the index.'],
        },
        inApp: 'The "Period comparison" card on a fund page shows all three for the same periods.',
      },
      {
        id: 'settlement',
        title: 'Price day and settlement',
        summary: 'When, and at what price, is an order filled?',
        points: [
          {
            term: 'Price not yet known',
            text: 'When you place a fund order, its price has not been published yet. The order is processed by the price day in the fund’s prospectus.',
          },
          {
            term: 'Cut-off time',
            text: 'For many funds, orders placed before the daily cut-off (often 13:30) join that day; later ones move to the next day.',
          },
          {
            term: 'Settlement',
            text: 'On a sale the money does not arrive at once. For equity funds the proceeds usually reach the account a few business days later, for money market funds sooner.',
          },
        ],
        example: { title: 'Tip', lines: ['The exact rules are in each fund’s prospectus; check the settlement time before selling.'] },
      },
    ],
    quiz: {
      question: 'Which is true for a fund with a risk score of 6?',
      options: [
        'Its price swung a lot in the past; the chance of losing value in a short time is high too.',
        'It guarantees a higher return.',
        'It is state-guaranteed and cannot lose value.',
      ],
      answer: 0,
      explanation: 'The risk score measures past swings. It guarantees no return; a high score means sharp moves in both directions.',
    },
  },
  {
    id: 'fx',
    label: 'FX & Inflation',
    title: 'Protecting against currency moves and inflation',
    intro: 'Keeping the value of money starts with measuring currency moves and inflation correctly.',
    icon: 'exchange',
    lessons: [
      {
        id: 'rates',
        title: 'How do exchange rates move?',
        summary: 'The price of one currency in another',
        points: [
          { term: 'Rate', text: 'If USD/TRY is 35, one dollar is 35 Turkish lira. When the rate rises, the lira has lost value against the dollar.' },
          {
            term: 'Drivers',
            text: 'Interest rate gaps, inflation gaps, foreign trade and confidence in the country move the rate. Short-term moves are very hard to predict.',
          },
        ],
        inApp: 'The menu at the top left holds the live rates band, and the FX screen has a currency converter.',
      },
      {
        id: 'tcmb',
        title: 'CBRT and inflation data',
        summary: 'Key dates on the calendar',
        points: [
          { term: 'Policy rate', text: 'Announced at the meetings of the Central Bank of the Republic of Türkiye (CBRT); it affects loan and deposit rates.' },
          { term: 'Inflation (CPI)', text: 'Published by TurkStat at the start of every month, for the previous month.' },
          { term: 'Indicative rates', text: 'The CBRT publishes indicative exchange rates on business days; many official calculations use them.' },
        ],
        inApp: 'When live rates cannot be reached, Esvex shows the CBRT’s daily rate as a fallback.',
      },
      {
        id: 'real',
        title: 'Real return',
        summary: 'What is left after inflation',
        points: [
          { term: 'Nominal return', text: 'How much your money grew in lira.' },
          { term: 'Real return', text: '(1 + return) ÷ (1 + inflation) − 1. It shows how much your purchasing power really changed.' },
          { term: 'Negative real return', text: 'If the return stays below inflation, purchasing power falls even though the lira amount grows.' },
        ],
        example: {
          title: 'Example',
          lines: ['Annual return 40%, inflation 30%.', 'Real return: 1.40 ÷ 1.30 − 1 ≈ 7.7% (not the simple difference of 10%).'],
        },
      },
      {
        id: 'basket',
        title: 'Baskets and diversification',
        summary: 'Not depending on a single asset',
        points: [
          { term: 'Currency basket', text: 'For example, holding half dollars and half euros reduces the effect of one currency’s sharp move.' },
          {
            term: 'Diversification',
            text: 'Spreading savings across assets that behave differently (lira deposits or funds, foreign currency, gold, stocks). They do not all move the same way at once.',
          },
          { term: 'Limit', text: 'Diversification does not remove losses; it reduces dependence on a single asset.' },
        ],
        inApp: 'Gram gold is calculated from the ounce price and the dollar rate; jewellers’ prices differ because of labour and spread.',
      },
    ],
    quiz: {
      question: 'If your annual return is 40% and inflation is 30%, what is the real return, roughly?',
      options: ['10%', '70%', '7.7%'],
      answer: 2,
      explanation: '1.40 ÷ 1.30 − 1 ≈ 0.077. Simple subtraction (40% − 30%) overstates the real return.',
    },
  },
  {
    id: 'leverage',
    label: 'Leverage',
    title: 'What is leveraged trading, and what are the risks?',
    intro: 'Leverage magnifies gains and losses alike. A small move against you can wipe out all the money put in.',
    icon: 'bolt',
    lessons: [
      {
        id: 'multiplier',
        title: 'Leverage multiplier',
        summary: 'A large position with little money',
        points: [
          { term: 'Multiplier', text: 'At 10× leverage, ₺10,000 of margin opens a ₺100,000 position.' },
          { term: 'Symmetry', text: 'Every 1% move in the price shows up as a 10% gain or loss on your margin.' },
        ],
        example: {
          title: 'Example (10×)',
          lines: ['If the price moves 3% your way, the margin grows 30%.', 'If the price moves 10% against you, the whole margin is lost.'],
        },
      },
      {
        id: 'etf',
        title: 'Leveraged ETFs',
        summary: '2 or 3 times the daily move',
        points: [
          {
            term: 'Daily target',
            text: 'These funds aim for 2 or 3 times an index’s daily move (e.g. 3× products on the Nasdaq 100). Inverse ETFs gain when the index falls.',
          },
          {
            term: 'Daily reset',
            text: 'The target is rebuilt every day. So over the long run it does not deliver 3 times the index return; in a choppy market value erodes.',
          },
        ],
        example: {
          title: 'Volatility decay',
          lines: ['Index: 100 → 110 (+10%) → 99 (−10%) = −1%.', '3× ETF: 100 → 130 (+30%) → 91 (−30%) = −9%.'],
        },
        inApp: 'The "Leveraged" list in the side menu shows these products with a "high risk" note.',
      },
      {
        id: 'viop',
        title: 'VİOP and warrants',
        summary: 'Futures contracts and products that carry a right',
        points: [
          {
            term: 'VİOP',
            text: 'Borsa İstanbul’s futures and options market. Index, stock or currency contracts are traded with little margin; profit and loss reach the margin every day.',
          },
          {
            term: 'Margin call',
            text: 'If losses push the margin below a set level, more margin is required; if it is not paid, the position can be closed.',
          },
          {
            term: 'Warrant',
            text: 'A product issued by brokers that gives the right to buy or sell at a set price. At expiry the right can be worthless and all the money paid can be lost.',
          },
        ],
        inApp: 'Esvex does not show VİOP or warrant data; this section is to get to know the ideas.',
      },
      {
        id: 'discipline',
        title: 'Risk limits and discipline',
        summary: 'Defining the loss in advance',
        points: [
          {
            term: 'Loss limit',
            text: 'Setting an amount before the trade — "this is the most I accept losing on this position" — reduces emotional decisions.',
          },
          {
            term: 'A condition written in advance',
            text: 'A price condition, such as a stop-loss order or the invalidation level in Esvex, defines in advance when the scenario breaks.',
          },
          { term: 'Position size', text: 'Trading leveraged products with a small part of total savings limits the effect of a loss.' },
        ],
      },
    ],
    quiz: {
      question: 'In a 3× ETF, if the index first rises 10% and then falls 10%, what happens to the ETF?',
      options: ['It breaks even.', 'It loses about 9%.', 'It gains 3%.'],
      answer: 1,
      explanation: '100 → 130 → 91. Because of the daily reset, in a choppy period the 3× product loses 9% while the index loses 1%.',
    },
  },
  {
    id: 'esvex',
    label: 'Esvex Indicators',
    title: 'How do you read Esvex indicators?',
    intro: 'The badges in the app summarise past prices and news. None of them is a forecast or a buy/sell signal.',
    icon: 'sparkle',
    lessons: [
      {
        id: 'trend',
        title: 'Trend badge',
        summary: 'Uptrend, Sideways, Oversold…',
        points: [
          {
            term: 'On the watchlist',
            text: 'With a daily RSI of 70 or more it says "Overbought", with 30 or less "Oversold". Otherwise, if the price is above its 20- and 50-day averages and momentum (RSI, MACD) points up it is "Uptrend", the opposite is "Downtrend", and the rest is "Sideways".',
          },
          {
            term: 'In the market directory',
            text: '"Leaning Up / Sideways / Leaning Down": where the price stands against its 20- and 50-day averages, and the direction of the 20-day average.',
          },
          { term: 'Reading it', text: 'The badge sums up the last few weeks; it does not say what happens tomorrow.' },
        ],
      },
      {
        id: 'regime',
        title: 'Market regime',
        summary: 'The mood of the overall market',
        points: [
          { term: 'What does it look at?', text: 'BIST 100 for BIST stocks, the S&P 500 for US stocks. No regime is shown for funds.' },
          {
            term: 'Bull',
            text: 'The index is above its 50-day average, that average is above the 200-day one, and the last 20 days’ return is positive.',
          },
          {
            term: 'High Volatility',
            text: 'The index is below its averages and falling, or daily swings have reached the highest band of the past year.',
          },
          { term: 'Sideways', text: 'Anything that fits neither of these.' },
        ],
        inApp: 'The regime badge on the analysis card lets you read a single stock’s view together with the overall market.',
      },
      {
        id: 'invalidation',
        title: 'Invalidation level',
        summary: 'The price at which the scenario breaks',
        points: [
          {
            term: 'What does it say?',
            text: 'It shows at which price the likely scenario of the analysis no longer holds. For example, "A daily close below ₺297.45 invalidates the bullish scenario".',
          },
          {
            term: 'How is it found?',
            text: 'It is placed a little beyond the nearest support or resistance, allowing for the stock’s normal daily range (ATR).',
          },
          { term: 'What it is not', text: 'It is not a target price or a stop-loss suggestion; it describes the edge of the scenario.' },
        ],
      },
      {
        id: 'scenarios',
        title: 'Scenarios and confidence',
        summary: 'Why so often "Balanced"?',
        points: [
          { term: 'Three scenarios', text: 'The analysis gives probabilities to bullish, base and bearish scenarios; it does not say "buy" or "sell".' },
          {
            term: 'Honest confidence',
            text: 'Past tests showed the technical score carries little reliable directional information. That is why most reports show "Balanced" as the main scenario and "Low" confidence; this is deliberate.',
          },
          {
            term: 'Who wrote the text?',
            text: 'The numbers come from code. If AI wrote the text it says "AI summary"; if it could not, it says a fixed template was used.',
          },
        ],
      },
      {
        id: 'radar',
        title: 'Radar and breaking news',
        summary: 'Moments worth attention',
        points: [
          {
            term: 'Radar',
            text: 'Lists the moments when triggers such as an RSI turn or a KAP disclosure come together for assets on your watchlist and in your portfolio.',
          },
          {
            term: 'Breaking',
            text: 'If there was an important KAP disclosure or strong news naming a single company in the last 24 hours, it shows above the watchlist.',
          },
          { term: 'Reading it', text: 'Both mean "worth a look", not "make a trade".' },
        ],
      },
    ],
    quiz: {
      question: 'What is the "invalidation level" on the analysis card?',
      options: ['A price condition that shows the scenario has broken.', 'The target price expected to be reached.', 'A stop-loss order suggested by the app.'],
      answer: 0,
      explanation: 'The level is neither a target nor a suggestion; if the price gets there, the current scenario no longer holds.',
    },
  },
];
