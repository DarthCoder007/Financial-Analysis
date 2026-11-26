/**
 * Financial literacy guide ("Eğitim"): fixed, curated text for complete beginners, in Turkish here and in English in
 * `academy.en.ts` (same ids and answers). No model writes or changes it, so it costs nothing to show. Each lesson is short (a few terms, one worked example, where it is in the app); numbers in
 * examples are illustrations, not market data. Nothing here tells the reader to buy or sell.
 */
import type { IconName } from '@/components/Icon';
import { getLang } from '@/i18n';

import { ACADEMY_DISCLAIMER_EN, TRACKS_EN } from './academy.en';

export type Point = { term: string; text: string };
export type Lesson = {
  id: string;
  title: string;
  /** One line under the title while the card is closed. */
  summary: string;
  points: Point[];
  example?: { title: string; lines: string[] };
  /** Where the reader meets it in Esvex. */
  inApp?: string;
};
export type Quiz = { question: string; options: string[]; answer: number; explanation: string };
export type Track = {
  id: string;
  /** Chip label. */
  label: string;
  title: string;
  intro: string;
  icon: IconName;
  lessons: Lesson[];
  quiz: Quiz;
};

const ACADEMY_DISCLAIMER_TR =
  'Bu rehber yalnızca eğitim amaçlıdır; yatırım danışmanlığı değildir ve hiçbir varlığı alma veya satma tavsiyesi içermez. Örneklerdeki sayılar konuyu anlatmak için seçilmiştir, gerçek piyasa verisi değildir. Yatırım kararlarınızı kendi araştırmanıza ve yetkili kurumların danışmanlığına dayanarak veriniz.';

/** The guide in the app language. */
export function tracks(): readonly Track[] {
  return getLang() === 'tr' ? TRACKS_TR : TRACKS_EN;
}

export function academyDisclaimer(): string {
  return getLang() === 'tr' ? ACADEMY_DISCLAIMER_TR : ACADEMY_DISCLAIMER_EN;
}

const TRACKS_TR: readonly Track[] = [
  {
    id: 'stocks',
    label: 'Hisse Analizi',
    title: 'Hisse senedi analizi nasıl yapılır?',
    intro: 'Bir hisseye bakarken tek bir sayıya değil, birlikte okunan birkaç işarete bakılır. Altı temel kavramla başlayın.',
    icon: 'chart',
    lessons: [
      {
        id: 'price',
        title: 'Fiyat ve günlük değişim',
        summary: 'Ekrandaki fiyat ve yüzde neyi anlatır?',
        points: [
          { term: 'Fiyat', text: 'Hissenin en son el değiştirdiği fiyattır. Borsa açıkken sürekli değişir.' },
          { term: 'Günlük değişim', text: 'Bugünkü fiyatın, bir önceki işlem gününün kapanış fiyatına göre yüzde farkıdır.' },
          { term: 'Gecikme', text: 'Ücretsiz BIST verisi genellikle 15 dakika gecikmelidir; bu yüzden ekrandaki fiyat anlık olmayabilir.' },
        ],
        example: {
          title: 'Örnek',
          lines: ['Dünkü kapanış 100 ₺, şimdiki fiyat 103 ₺.', 'Günlük değişim: (103 − 100) ÷ 100 = +%3.'],
        },
        inApp: 'Varlık sayfasının üstünde fiyat, günlük değişim ve veri kaynağı (ör. "15 dk gecikmeli") birlikte yazar.',
      },
      {
        id: 'volume',
        title: 'Hacim (Volume)',
        summary: 'Hareketin arkasında ne kadar işlem var?',
        points: [
          { term: 'Hacim', text: 'Belirli bir sürede el değiştiren hisse adedidir. Bir hareketin ne kadar katılımla olduğunu gösterir.' },
          {
            term: 'Yüksek hacim',
            text: 'Yükseliş ya da düşüş yüksek hacimle oluyorsa, hareketi çok sayıda alıcı ve satıcı paylaşıyor demektir.',
          },
          { term: 'Düşük hacim', text: 'Az işlemle oluşan sert hareketler daha kolay geri dönebilir; tek başına güçlü bir işaret sayılmaz.' },
        ],
        example: {
          title: 'Örnek',
          lines: [
            'Bir hisse günde ortalama 2 milyon adet işlem görüyor.',
            'Bugün fiyat %4 yükseldi ve hacim 6 milyona çıktı: yükselişe her zamankinden çok daha fazla işlem eşlik etti.',
          ],
        },
        inApp: 'Fiyat grafiğinin hemen altındaki çubuklar hacimdir; bir çubuğa dokununca o günün hacmini görürsünüz.',
      },
      {
        id: 'levels',
        title: 'Destek ve direnç',
        summary: 'Fiyatın geçmişte durakladığı bölgeler',
        points: [
          { term: 'Destek', text: 'Fiyatın geçmişte düşerken durduğu ve alıcıların arttığı fiyat bölgesidir.' },
          { term: 'Direnç', text: 'Fiyatın geçmişte yükselirken durduğu ve satıcıların arttığı bölgedir.' },
          {
            term: 'Kırılım',
            text: 'Bu bölgeler kesin çizgiler değildir. Kalıcı olarak aşıldıklarında rol değiştirebilir: aşılan direnç sonra destek gibi davranabilir.',
          },
        ],
        example: {
          title: 'Örnek',
          lines: [
            'Hisse son aylarda üç kez 48–50 ₺ civarında düşüşü durdurdu: bu bölge bir destektir.',
            'Fiyat bu bölgenin altında günlerce kapanırsa destek kırılmış sayılır.',
          ],
        },
        inApp: 'Analiz kartında "Destek Testi", "Direnç Kırılımı" gibi rozetler bu davranışları anlatır.',
      },
      {
        id: 'multiples',
        title: 'F/K ve PD/DD çarpanları',
        summary: 'Şirketin fiyatını kârı ve özkaynağıyla kıyaslamak',
        points: [
          {
            term: 'F/K (Fiyat/Kazanç)',
            text: 'Piyasa değeri ÷ yıllık net kâr. Kâr aynı kalsaydı, şirketin bugünkü fiyatını kaç yıllık kârının karşıladığını gösterir.',
          },
          {
            term: 'PD/DD (Piyasa Değeri/Defter Değeri)',
            text: 'Piyasa değeri ÷ özkaynak. 1’in altı, piyasanın şirketi defterdeki özkaynağından daha düşük fiyatladığını gösterir.',
          },
          {
            term: 'Nasıl kıyaslanır?',
            text: 'Çarpanlar tek başına "ucuz" ya da "pahalı" demez; aynı sektördeki şirketlerle ve şirketin kendi geçmişiyle kıyaslanır. Zarar eden şirkette F/K anlamını yitirir.',
          },
        ],
        example: {
          title: 'Örnek',
          lines: [
            'Piyasa değeri 10 milyar ₺, yıllık net kâr 1 milyar ₺ → F/K = 10.',
            'Özkaynak 5 milyar ₺ → PD/DD = 10 ÷ 5 = 2.',
          ],
        },
        inApp: 'Varlık sayfasındaki "Temel göstergeler" bölümünde F/K, PD/DD ve piyasa değeri yer alır.',
      },
      {
        id: 'oscillators',
        title: 'RSI ve MACD',
        summary: 'Hızı ve ivmeyi ölçen iki gösterge',
        points: [
          {
            term: 'RSI (0–100)',
            text: 'Son 14 günde yükselişlerin düşüşlere göre gücünü ölçer. 70 üstü "aşırı alım", 30 altı "aşırı satım" bölgesi sayılır.',
          },
          {
            term: 'Dikkat',
            text: 'Aşırı alım, fiyatın kısa sürede hızlı yükseldiğini anlatır; düşeceği anlamına gelmez. Güçlü trendlerde RSI uzun süre 70 üstünde kalabilir.',
          },
          {
            term: 'MACD',
            text: '12 ve 26 günlük ortalamaların farkıdır. 9 günlük sinyal çizgisinin üstüne çıkması ivmenin arttığını, altına inmesi azaldığını gösterir.',
          },
        ],
        inApp: 'Varlık sayfasında "RSI" ve "MACD" panellerini açarak grafiğin altında görebilirsiniz. İkisi de geçmiş fiyatlardan hesaplanır.',
      },
      {
        id: 'kap',
        title: 'KAP bildirimlerini okumak',
        summary: 'Şirketin resmi açıklamaları',
        points: [
          {
            term: 'KAP',
            text: 'Kamuyu Aydınlatma Platformu. Borsadaki şirketler fiyatı etkileyebilecek gelişmeleri buraya bildirmek zorundadır.',
          },
          {
            term: 'Sık görülen türler',
            text: 'Özel durum açıklaması (yeni iş, dava, yatırım), finansal rapor (çeyrek sonuçları), kâr payı (temettü) ve sermaye artırımı.',
          },
          {
            term: 'Bedelsiz ve bedelli',
            text: 'Bedelsiz sermaye artırımında şirkete yeni para girmez: hisse sayısı artar, fiyat aynı oranda düzeltilir. Bedelli artırımda ortaklardan yeni para toplanır.',
          },
        ],
        example: {
          title: 'İpucu',
          lines: ['Haber başlığı yerine bildirimin kendisini okuyun: tutar, süre ve karşı taraf genellikle orada yazar.'],
        },
        inApp: 'Varlık sayfasındaki haber akışında KAP bildirimleri işaretlidir; önemli olanlar Takip Listesi’nde "Acil gelişme" bandında da görünür.',
      },
    ],
    quiz: {
      question: 'Bir hissenin F/K oranı 8, aynı sektörün ortalaması 15. Bu tek başına ne anlatır?',
      options: [
        'Hisse kesinlikle ucuzdur ve yükselecektir.',
        'Piyasa bu şirketin kârını sektöre göre daha düşük fiyatlıyor; nedenini araştırmak gerekir.',
        'Şirket zarar ediyordur.',
      ],
      answer: 1,
      explanation: 'Düşük F/K bir soru işaretidir, cevap değildir: kârın düşmesi beklentisi, borç veya tek seferlik kâr gibi nedenler olabilir.',
    },
  },
  {
    id: 'funds',
    label: 'Fon Seçimi',
    title: 'Yatırım fonu (TEFAS) nasıl seçilir?',
    intro: 'Fonun adı her şeyi anlatmaz. Neye yatırım yaptığına, ne kadar dalgalandığına ve neyle kıyaslandığına bakın.',
    icon: 'layers',
    lessons: [
      {
        id: 'what',
        title: 'Yatırım fonu nedir?',
        summary: 'Birçok yatırımcının ortak sepeti',
        points: [
          {
            term: 'Ortak sepet',
            text: 'Birçok yatırımcının parası bir araya getirilir ve portföy yöneticisi tarafından fonun izahnamesindeki kurallara göre yönetilir.',
          },
          { term: 'Tek fiyat', text: 'Fonun fiyatı günde bir kez açıklanır; gün içinde değişmez.' },
          { term: 'Ücretler', text: 'Yönetim ücreti fon fiyatına zaten yansımıştır; ayrıca ödenmez ama getiriyi azaltır.' },
        ],
        inApp: 'Fon sayfasında "TEFAS · Günde tek fiyat" yazar ve grafikte 1 günlük aralık yoktur.',
      },
      {
        id: 'allocation',
        title: 'Varlık dağılımı',
        summary: 'Fon parayı neye yatırıyor?',
        points: [
          { term: 'Dağılım', text: 'Hisse, devlet tahvili, mevduat ve repo, altın, yabancı hisse gibi kalemlerin yüzdeleridir.' },
          {
            term: 'Neden önemli?',
            text: 'Aynı adı taşıyan iki fon çok farklı şeylere yatırım yapabilir. Fonun nasıl davranacağını adından çok dağılımı belirler.',
          },
        ],
        example: {
          title: 'Örnek',
          lines: ['%80 hisse, %20 mevduat taşıyan bir fon borsayla birlikte daha çok dalgalanır.', '%90 kısa vadeli mevduat ve repo taşıyan bir fon çok daha sakin hareket eder.'],
        },
        inApp: 'Fon sayfasındaki "Varlık dağılımı ve fon künyesi" bölümünü açın.',
      },
      {
        id: 'risk',
        title: 'Risk değeri (1–7)',
        summary: 'Fiyat ne kadar dalgalanıyor?',
        points: [
          { term: 'Ölçek', text: 'Fonun geçmiş fiyat dalgalanmasına göre hesaplanır: 1 en sakin, 7 en dalgalı fonlardır.' },
          {
            term: 'Yanlış okuma',
            text: 'Yüksek risk değeri daha yüksek getiri vaat etmez; değerin kısa sürede sert düşebileceğini de gösterir.',
          },
          { term: 'Zaman ufku', text: 'Parayı kısa süre sonra kullanacak biri için yüksek dalgalanma daha büyük bir sorundur.' },
        ],
        inApp: 'Fon künyesinde risk değeri 7 adımlık bir çubukla gösterilir.',
      },
      {
        id: 'benchmark',
        title: 'Dolar ve BIST 100 ile kıyaslama',
        summary: 'Getiri neye göre iyi?',
        points: [
          { term: 'Kıyaslama', text: 'Fonun getirisini aynı dönemde dolar ve BIST 100 ile yan yana koymak, getirinin anlamını gösterir.' },
          { term: 'Geçmiş', text: 'Geçmiş getiriler gelecekteki getirinin göstergesi değildir.' },
        ],
        example: {
          title: 'Örnek',
          lines: ['Fon 1 yılda %35, dolar %25, BIST 100 %45 kazandırdı.', 'Fon dolardan iyi, endeksten geride kalmış.'],
        },
        inApp: 'Fon sayfasındaki "Dönemsel kıyaslama" kartı bu üçünü aynı dönemler için gösterir.',
      },
      {
        id: 'settlement',
        title: 'Fiyat günü ve valör',
        summary: 'Emir ne zaman, hangi fiyattan gerçekleşir?',
        points: [
          {
            term: 'Fiyat belli değildir',
            text: 'Fon emri verdiğinizde işlem fiyatı henüz açıklanmamıştır. Emir, fonun izahnamesindeki fiyat gününe göre işlenir.',
          },
          {
            term: 'Kesim saati',
            text: 'Birçok fonda gün içindeki kesim saatinden (genellikle 13.30) önce verilen emirler o günün sırasına girer; sonrakiler bir gün kayar.',
          },
          {
            term: 'Valör',
            text: 'Satışta para hemen gelmez. Hisse senedi fonlarında satış tutarı genellikle birkaç iş günü sonra, para piyasası fonlarında daha kısa sürede hesaba geçer.',
          },
        ],
        example: { title: 'İpucu', lines: ['Kesin kurallar her fonun izahnamesinde yazar; satıştan önce valör süresine bakın.'] },
      },
    ],
    quiz: {
      question: 'Risk değeri 6 olan bir fon için hangisi doğrudur?',
      options: [
        'Fiyatı geçmişte çok dalgalanmıştır; kısa sürede değer kaybetme ihtimali de yüksektir.',
        'Daha yüksek getiri garanti eder.',
        'Devlet güvencesindedir, değer kaybetmez.',
      ],
      answer: 0,
      explanation: 'Risk değeri geçmiş dalgalanmayı ölçer. Getiri garantisi vermez; yüksek değer, iki yönde de sert hareket anlamına gelir.',
    },
  },
  {
    id: 'fx',
    label: 'Döviz & Enflasyon',
    title: 'Döviz ve enflasyondan korunma',
    intro: 'Paranın değerini korumak, kur hareketini ve enflasyonu doğru ölçmekle başlar.',
    icon: 'exchange',
    lessons: [
      {
        id: 'rates',
        title: 'Kur nasıl hareket eder?',
        summary: 'İki paranın birbirine göre fiyatı',
        points: [
          { term: 'Kur', text: 'USD/TRY 35 ise 1 dolar 35 Türk lirasıdır. Kur yükseldiğinde TL, dolara göre değer kaybetmiştir.' },
          {
            term: 'Etkenler',
            text: 'Faiz farkı, enflasyon farkı, dış ticaret ve ülkeye duyulan güven kuru etkiler. Kısa vadeli kur hareketini tahmin etmek çok zordur.',
          },
        ],
        inApp: 'Sol üstteki menüde Canlı Kur bandı ve Döviz ekranındaki kur çevirici yer alır.',
      },
      {
        id: 'tcmb',
        title: 'TCMB ve enflasyon verileri',
        summary: 'Takvimdeki önemli açıklamalar',
        points: [
          { term: 'Politika faizi', text: 'TCMB Para Politikası Kurulu toplantılarında açıklanır; kredi ve mevduat faizlerini etkiler.' },
          { term: 'Enflasyon (TÜFE)', text: 'TÜİK tarafından her ayın başında, bir önceki ay için açıklanır.' },
          { term: 'Gösterge kurlar', text: 'TCMB iş günlerinde gösterge döviz kurlarını yayımlar; birçok resmi hesaplamada bu kurlar kullanılır.' },
        ],
        inApp: 'Canlı kurlara ulaşılamadığında Esvex TCMB’nin günlük kurunu yedek olarak gösterir.',
      },
      {
        id: 'real',
        title: 'Reel getiri',
        summary: 'Enflasyondan sonra elde kalan',
        points: [
          { term: 'Nominal getiri', text: 'Paranızın TL olarak artış oranıdır.' },
          { term: 'Reel getiri', text: '(1 + getiri) ÷ (1 + enflasyon) − 1. Alım gücünüzün gerçekte ne kadar değiştiğini gösterir.' },
          { term: 'Eksi reel getiri', text: 'Getiri enflasyonun altında kalırsa para TL olarak artsa bile alım gücü azalır.' },
        ],
        example: {
          title: 'Örnek',
          lines: ['Yıllık getiri %40, enflasyon %30.', 'Reel getiri: 1,40 ÷ 1,30 − 1 ≈ %7,7 (basit fark olan %10 değil).'],
        },
      },
      {
        id: 'basket',
        title: 'Sepet ve çeşitlendirme',
        summary: 'Tek bir varlığa bağlı kalmamak',
        points: [
          { term: 'Döviz sepeti', text: 'Örneğin yarı dolar, yarı euro tutmak; tek bir paranın sert hareketinin etkisini azaltır.' },
          {
            term: 'Çeşitlendirme',
            text: 'Birikimi farklı davranan varlıklara (TL mevduat veya fon, döviz, altın, hisse) dağıtmak. Hepsi aynı anda aynı yöne gitmez.',
          },
          { term: 'Sınır', text: 'Çeşitlendirme kaybı ortadan kaldırmaz; tek bir varlığa bağımlılığı azaltır.' },
        ],
        inApp: 'Gram altın, ons fiyatı ve dolar kurundan hesaplanır; kuyumcu fiyatları işçilik ve makas nedeniyle farklıdır.',
      },
    ],
    quiz: {
      question: 'Yıllık getiriniz %40, enflasyon %30 ise reel getiri yaklaşık kaçtır?',
      options: ['%10', '%70', '%7,7'],
      answer: 2,
      explanation: '1,40 ÷ 1,30 − 1 ≈ 0,077. Basit çıkarma (%40 − %30) reel getiriyi olduğundan yüksek gösterir.',
    },
  },
  {
    id: 'leverage',
    label: 'Kaldıraç',
    title: 'Kaldıraçlı işlemler nedir, riskleri nelerdir?',
    intro: 'Kaldıraç kazancı da kaybı da büyütür. Küçük bir ters hareket, yatırılan paranın tamamını götürebilir.',
    icon: 'bolt',
    lessons: [
      {
        id: 'multiplier',
        title: 'Kaldıraç çarpanı',
        summary: 'Az parayla büyük pozisyon',
        points: [
          { term: 'Çarpan', text: '10 kat kaldıraçta 10.000 ₺ teminatla 100.000 ₺’lik bir pozisyon açılır.' },
          { term: 'Simetri', text: 'Fiyattaki her %1’lik hareket teminatınızda %10’luk kazanç ya da kayıp olarak görünür.' },
        ],
        example: {
          title: 'Örnek (10 kat)',
          lines: ['Fiyat lehinize %3 giderse teminat %30 artar.', 'Fiyat aleyhinize %10 giderse teminatın tamamı kaybedilir.'],
        },
      },
      {
        id: 'etf',
        title: 'Kaldıraçlı ETF’ler',
        summary: 'Günlük hareketin 2 veya 3 katı',
        points: [
          {
            term: 'Günlük hedef',
            text: 'Bu fonlar bir endeksin günlük hareketinin 2 ya da 3 katını hedefler (ör. Nasdaq 100 için 3 katlı ürünler). Ters ETF’ler endeks düşerken kazanır.',
          },
          {
            term: 'Günlük sıfırlanma',
            text: 'Hedef her gün yeniden kurulur. Bu yüzden uzun vadede endeksin 3 katı getiriyi vermez; dalgalı piyasada değer erir.',
          },
        ],
        example: {
          title: 'Dalgalanma kaybı',
          lines: ['Endeks: 100 → 110 (+%10) → 99 (−%10) = −%1.', '3 katlı ETF: 100 → 130 (+%30) → 91 (−%30) = −%9.'],
        },
        inApp: 'Sol menüdeki "Kaldıraçlı İşlemler" listesi bu ürünleri "yüksek risk" notuyla gösterir.',
      },
      {
        id: 'viop',
        title: 'VİOP ve varant',
        summary: 'Vadeli kontratlar ve hak taşıyan ürünler',
        points: [
          {
            term: 'VİOP',
            text: 'Borsa İstanbul’un vadeli işlem ve opsiyon piyasası. Az teminatla endeks, hisse veya döviz kontratı alınıp satılır; kâr ve zarar her gün teminata yansır.',
          },
          {
            term: 'Ek teminat',
            text: 'Zarar teminatı belirli bir seviyenin altına düşürürse ek teminat istenir; yatırılmazsa pozisyon kapatılabilir.',
          },
          {
            term: 'Varant',
            text: 'Belirli bir fiyattan alma veya satma hakkı veren, aracı kurumların çıkardığı üründür. Vade sonunda hak değersiz kalabilir ve ödenen paranın tamamı kaybedilebilir.',
          },
        ],
        inApp: 'Esvex VİOP ve varant verisi göstermez; bu bölüm kavramları tanımanız içindir.',
      },
      {
        id: 'discipline',
        title: 'Risk sınırı ve disiplin',
        summary: 'Kaybı önceden tanımlamak',
        points: [
          {
            term: 'Kayıp sınırı',
            text: 'İşlemden önce "bu pozisyonda en fazla şu kadarını kaybetmeyi kabul ediyorum" diye bir tutar belirlemek, duygusal kararları azaltır.',
          },
          {
            term: 'Önceden yazılmış koşul',
            text: 'Zarar-kes emri ya da Esvex’teki geçersiz kılma eşiği gibi bir fiyat koşulu, senaryonun ne zaman bozulduğunu önceden tanımlar.',
          },
          { term: 'Pozisyon büyüklüğü', text: 'Kaldıraçlı ürünlerde toplam birikimin küçük bir parçasıyla işlem yapmak kaybın etkisini sınırlar.' },
        ],
      },
    ],
    quiz: {
      question: '3 katlı bir ETF’de endeks önce %10 yükselip sonra %10 düşerse ETF ne olur?',
      options: ['Başa baş kalır.', 'Yaklaşık %9 değer kaybeder.', '%3 kazanır.'],
      answer: 1,
      explanation: '100 → 130 → 91. Günlük sıfırlanma nedeniyle dalgalı bir dönemde endeks %1 kaybederken 3 katlı ürün %9 kaybeder.',
    },
  },
  {
    id: 'esvex',
    label: 'Esvex Göstergeleri',
    title: 'Esvex göstergeleri nasıl okunur?',
    intro: 'Uygulamadaki rozetler geçmiş fiyatları ve haberleri özetler. Hiçbiri gelecek tahmini ya da al/sat sinyali değildir.',
    icon: 'sparkle',
    lessons: [
      {
        id: 'trend',
        title: 'Eğilim rozeti',
        summary: 'Yükselen trend, Yatay, Aşırı satım…',
        points: [
          {
            term: 'Takip listesinde',
            text: 'Günlük RSI 70 ve üstündeyse "Aşırı alım", 30 ve altındaysa "Aşırı satım" yazar. Diğer durumlarda fiyat 20 ve 50 günlük ortalamalarının üstünde ve ivme (RSI, MACD) yukarıysa "Yükselen trend", tersi "Düşen trend", gerisi "Yatay" olur.',
          },
          {
            term: 'Piyasa dizininde',
            text: '"Artışa Meyilli / Yatay / Azalışa Meyilli": fiyatın 20 ve 50 günlük ortalamalarına göre konumu ve 20 günlük ortalamanın yönü.',
          },
          { term: 'Okuma', text: 'Rozet son haftaların özetidir; yarın ne olacağını söylemez.' },
        ],
      },
      {
        id: 'regime',
        title: 'Piyasa rejimi',
        summary: 'Genel piyasanın havası',
        points: [
          { term: 'Neye bakar?', text: 'BIST hisselerinde BIST 100, ABD hisselerinde S&P 500. Fonlarda rejim gösterilmez.' },
          {
            term: 'Boğa',
            text: 'Endeks 50 günlük ortalamasının, bu ortalama da 200 günlük ortalamanın üstünde ve son 20 günün getirisi pozitif.',
          },
          {
            term: 'Yüksek Volatilite',
            text: 'Endeks ortalamalarının altında ve düşüşte, ya da günlük dalgalanma son bir yılın en yüksek dilimine çıkmış.',
          },
          { term: 'Yatay', text: 'Bu ikisine uymayan her durum.' },
        ],
        inApp: 'Analiz kartındaki rejim rozeti, tek bir hissenin görünümünü genel piyasayla birlikte okumanızı sağlar.',
      },
      {
        id: 'invalidation',
        title: 'Geçersiz kılma eşiği',
        summary: 'Senaryonun bozulduğu fiyat',
        points: [
          {
            term: 'Ne söyler?',
            text: 'Analizdeki olası senaryonun hangi fiyatta artık geçerli sayılmayacağını gösterir. Örneğin "297,45 ₺ altında günlük kapanış yükseliş senaryosunu geçersiz kılar".',
          },
          {
            term: 'Nasıl bulunur?',
            text: 'En yakın destek ya da direncin biraz ötesine, hissenin normal günlük dalgalanması (ATR) hesaba katılarak konur.',
          },
          { term: 'Ne değildir?', text: 'Hedef fiyat ya da zarar-kes önerisi değildir; senaryonun sınırını anlatır.' },
        ],
      },
      {
        id: 'scenarios',
        title: 'Senaryolar ve güven',
        summary: 'Neden çoğu zaman "Dengeli"?',
        points: [
          { term: 'Üç senaryo', text: 'Analiz yükseliş, baz ve düşüş senaryolarına olasılık verir; "al" ya da "sat" demez.' },
          {
            term: 'Dürüst güven',
            text: 'Geçmiş testlerde teknik skorun güçlü bir yön bilgisi taşımadığı görüldü. Bu yüzden çoğu raporda baskın senaryo "Dengeli", güven "Düşük" çıkar; bu bilinçli bir tercihtir.',
          },
          {
            term: 'Metin kimden?',
            text: 'Sayılar koddan gelir. Metni yapay zeka yazdıysa "Yapay zeka özeti", yazamadıysa sabit şablon kullanıldığı belirtilir.',
          },
        ],
      },
      {
        id: 'radar',
        title: 'Radar ve acil gelişme',
        summary: 'Dikkat edilecek anlar',
        points: [
          {
            term: 'Radar',
            text: 'Takip ve portföyünüzdeki varlıklarda RSI dönüşü, KAP bildirimi gibi tetikleyicilerin bir araya geldiği anları listeler.',
          },
          {
            term: 'Acil gelişme',
            text: 'Son 24 saatte önemli bir KAP bildirimi ya da tek şirketi anan güçlü bir haber varsa Takip Listesi’nin üstünde görünür.',
          },
          { term: 'Okuma', text: 'İkisi de "bakmaya değer" demektir, "işlem yap" demek değildir.' },
        ],
      },
    ],
    quiz: {
      question: 'Analiz kartındaki "geçersiz kılma eşiği" nedir?',
      options: [
        'Senaryonun bozulduğunu gösteren fiyat koşulu.',
        'Ulaşılması beklenen hedef fiyat.',
        'Uygulamanın önerdiği zarar-kes emri.',
      ],
      answer: 0,
      explanation: 'Eşik bir hedef ya da öneri değildir; fiyat oraya ulaşırsa mevcut senaryonun artık geçerli olmadığını anlatır.',
    },
  },
];
