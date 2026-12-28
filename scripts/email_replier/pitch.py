"""CUSTOMER MAILS -> A PRO SALES PITCH (28 Dec 2026).

Rule (CORE_RULES section 3): a person who writes that they want to go viral / grow / get views gets a fixed, checked ViralRocket Pro text in
their language: website prices page first, then the iPhone app. Never the free analysis, never a price (it depends on the country), never a
promise of results, always "we". No model writes any of it.

Pure rules, no network, no secrets, no real mail text (public repo). Shared by the email replier (scripts/email_replier), the mail router
(scripts/mail_router) and the action tracker (scripts/reports), so all three sort such a mail the same way.
"""
import datetime
import hashlib
import html
import re

SITE = "https://viralrocket.ai"
APP_URL = "https://apps.apple.com/app/id6843339016"      # also how we recognise a pitch we already sent
CONTACT = "contact@inayaflow.ai"
FROM_NAME = "ViralRocket team"
MAX_CUSTOMER_WORDS = 60                                  # the rule only judges short mails; longer ones are the model's call


def pricing_url(lang):
    return SITE + "/pricing" if lang == "en" else "%s/%s/pricing" % (SITE, lang)


# ---------- the texts: one per language of the website (genie i18n/routing.ts; every link opened 28 Dec 2026) ----------
# "{name}" = " Ana"-style first name or "". The French text is the approved model; the others say the same.
# The Arabic one is put together from lines that are already live on the Arabic site (genie messages/ar.json), so it has its own "english".
TEMPLATES = {
    "en": {"subject": "Go viral on TikTok: your plan with ViralRocket Pro", "body": """Hi{name},

You want to go viral on TikTok? That is exactly why we built ViralRocket Pro.

Many creators post at random and hope it works. With Pro, you know what to film, what to say and when to post:

- Video ideas made for your account
- Scripts ready to film: all you have to do is press record
- The analysis of any video, so you understand why it worked
- The right hashtags and your best posting times
- The full analysis of your account: what holds you back and how to fix it

So every video you post has a better chance of taking off.

Go Pro here:
{pricing}

Have an iPhone? Our app is also on the App Store:
{app}

You can cancel any time, no commitment.

A question before you start? Reply to this email and we will help you.

Talk soon,
The ViralRocket team"""},
    "fr": {"subject": "Devenir viral sur TikTok : votre plan avec ViralRocket Pro", "body": """Bonjour{name},

Vous voulez devenir viral sur TikTok ? C'est exactement pour cela que nous avons créé ViralRocket Pro.

Beaucoup de créateurs publient au hasard et espèrent que ça marche. Avec Pro, vous savez quoi filmer, quoi dire et quand publier :

- Des idées de vidéos adaptées à votre compte
- Des scripts prêts à filmer : il ne vous reste qu'à appuyer sur « enregistrer »
- L'analyse de n'importe quelle vidéo, pour comprendre pourquoi elle a marché
- Les bons hashtags et vos meilleurs horaires de publication
- L'analyse complète de votre compte : ce qui vous freine et comment le corriger

Chaque vidéo que vous publiez a ainsi plus de chances de décoller.

Passez à Pro ici :
{pricing}

Vous avez un iPhone ? Notre application est aussi sur l'App Store :
{app}

Vous pouvez annuler quand vous voulez, sans engagement.

Une question avant de commencer ? Répondez à cet e-mail, nous vous aiderons.

À très vite,
L'équipe ViralRocket"""},
    "es": {"subject": "Hazte viral en TikTok: tu plan con ViralRocket Pro", "body": """Hola{name},

¿Quieres hacerte viral en TikTok? Justo para eso creamos ViralRocket Pro.

Muchos creadores publican al azar y esperan que funcione. Con Pro sabes qué grabar, qué decir y cuándo publicar:

- Ideas de videos adaptadas a tu cuenta
- Guiones listos para grabar: solo tienes que darle a «grabar»
- El análisis de cualquier video, para entender por qué funcionó
- Los hashtags adecuados y tus mejores horarios de publicación
- El análisis completo de tu cuenta: qué te frena y cómo corregirlo

Así, cada video que publicas tiene más posibilidades de despegar.

Pásate a Pro aquí:
{pricing}

¿Tienes un iPhone? Nuestra aplicación también está en el App Store:
{app}

Puedes cancelar cuando quieras, sin compromiso.

¿Alguna pregunta antes de empezar? Responde a este correo y te ayudamos.

Hasta pronto,
El equipo de ViralRocket"""},
    "de": {"subject": "Viral gehen auf TikTok: dein Plan mit ViralRocket Pro", "body": """Hallo{name},

du willst auf TikTok viral gehen? Genau dafür haben wir ViralRocket Pro entwickelt.

Viele Creator posten auf gut Glück und hoffen, dass es klappt. Mit Pro weißt du, was du filmst, was du sagst und wann du postest:

- Videoideen, die zu deinem Account passen
- Drehfertige Skripte: Du musst nur noch auf „Aufnahme“ drücken
- Die Analyse jedes beliebigen Videos, damit du verstehst, warum es funktioniert hat
- Die richtigen Hashtags und deine besten Posting-Zeiten
- Die komplette Analyse deines Accounts: was dich bremst und wie du es behebst

So hat jedes Video, das du postest, bessere Chancen durchzustarten.

Hol dir Pro hier:
{pricing}

Du hast ein iPhone? Unsere App gibt es auch im App Store:
{app}

Du kannst jederzeit kündigen, ohne Bindung.

Noch eine Frage, bevor du startest? Antworte auf diese E-Mail, wir helfen dir.

Bis bald,
Dein ViralRocket-Team"""},
    "pt": {"subject": "Viralizar no TikTok: seu plano com o ViralRocket Pro", "body": """Olá{name},

Quer viralizar no TikTok? Foi exatamente para isso que criamos o ViralRocket Pro.

Muitos criadores postam sem um plano e torcem para dar certo. Com o Pro, você sabe o que gravar, o que dizer e quando postar:

- Ideias de vídeos sob medida para a sua conta
- Roteiros prontos para gravar: é só apertar o botão de gravar
- A análise de qualquer vídeo, para entender por que ele funcionou
- As hashtags certas e os seus melhores horários para postar
- A análise completa da sua conta: o que está travando você e como corrigir

Assim, cada vídeo que você posta tem mais chances de decolar.

Assine o Pro aqui:
{pricing}

Tem um iPhone? Nosso aplicativo também está na App Store:
{app}

Você pode cancelar quando quiser, sem fidelidade.

Alguma dúvida antes de começar? Responda a este e-mail e nós ajudamos você.

Até breve,
Equipe ViralRocket"""},
    "it": {"subject": "Diventare virale su TikTok: il tuo piano con ViralRocket Pro", "body": """Ciao{name},

vuoi diventare virale su TikTok? È proprio per questo che abbiamo creato ViralRocket Pro.

Molti creator pubblicano a caso e sperano che funzioni. Con Pro sai cosa girare, cosa dire e quando pubblicare:

- Idee per i video su misura per il tuo account
- Script pronti da girare: devi solo premere «registra»
- L'analisi di qualsiasi video, per capire perché ha funzionato
- Gli hashtag giusti e i tuoi orari migliori per pubblicare
- L'analisi completa del tuo account: cosa ti frena e come correggerlo

Così ogni video che pubblichi ha più possibilità di decollare.

Passa a Pro qui:
{pricing}

Hai un iPhone? La nostra app è anche sull'App Store:
{app}

Puoi annullare quando vuoi, senza vincoli.

Una domanda prima di iniziare? Rispondi a questa e-mail e ti aiutiamo.

A presto,
Il team di ViralRocket"""},
    "nl": {"subject": "Viraal gaan op TikTok: jouw plan met ViralRocket Pro", "body": """Hoi{name},

Wil je viraal gaan op TikTok? Precies daarvoor hebben we ViralRocket Pro gemaakt.

Veel creators posten op goed geluk en hopen dat het werkt. Met Pro weet je wat je filmt, wat je zegt en wanneer je post:

- Video-ideeën die bij jouw account passen
- Filmklare scripts: je hoeft alleen nog op opnemen te drukken
- De analyse van elke video, zodat je begrijpt waarom die werkte
- De juiste hashtags en jouw beste posttijden
- De volledige analyse van je account: wat je tegenhoudt en hoe je het oplost

Zo heeft elke video die je plaatst meer kans om door te breken.

Stap hier over op Pro:
{pricing}

Heb je een iPhone? Onze app staat ook in de App Store:
{app}

Je kunt altijd opzeggen, zonder verplichtingen.

Nog een vraag voordat je begint? Beantwoord deze e-mail en we helpen je.

Tot snel,
Het ViralRocket-team"""},
    "pl": {"subject": "Viral na TikToku: Twój plan z ViralRocket Pro", "body": """Cześć{name},

chcesz, żeby Twoje filmy na TikToku stały się viralami? Właśnie po to stworzyliśmy ViralRocket Pro.

Wielu twórców publikuje na chybił trafił i liczy, że się uda. Z Pro wiesz, co nagrać, co powiedzieć i kiedy opublikować:

- Pomysły na filmy dopasowane do Twojego konta
- Scenariusze gotowe do nagrania: wystarczy nacisnąć „nagrywaj”
- Analiza dowolnego filmu, żeby zrozumieć, dlaczego zadziałał
- Właściwe hashtagi i Twoje najlepsze godziny publikacji
- Pełna analiza Twojego konta: co Cię hamuje i jak to naprawić

Dzięki temu każdy film, który publikujesz, ma większą szansę się wybić.

Przejdź na Pro tutaj:
{pricing}

Masz iPhone'a? Nasza aplikacja jest też w App Store:
{app}

Możesz anulować w każdej chwili, bez zobowiązań.

Masz pytanie, zanim zaczniesz? Odpowiedz na tego e-maila, a pomożemy.

Do usłyszenia,
Zespół ViralRocket"""},
    "tr": {"subject": "TikTok'ta viral ol: ViralRocket Pro ile planın", "body": """Merhaba{name},

TikTok'ta viral olmak mı istiyorsun? ViralRocket Pro'yu tam da bunun için geliştirdik.

Birçok içerik üreticisi rastgele paylaşıp tutmasını umuyor. Pro ile ne çekeceğini, ne söyleyeceğini ve ne zaman paylaşacağını bilirsin:

- Hesabına özel video fikirleri
- Çekime hazır senaryolar: sana sadece kayda basmak kalır
- İstediğin videonun analizi: neden tuttuğunu anlarsın
- Doğru hashtag'ler ve en iyi paylaşım saatlerin
- Hesabının tam analizi: seni neyin geride tuttuğu ve nasıl düzelteceğin

Böylece paylaştığın her videonun öne çıkma şansı artar.

Pro'ya buradan geç:
{pricing}

iPhone'un mu var? Uygulamamız App Store'da da var:
{app}

İstediğin zaman iptal edebilirsin, taahhüt yok.

Başlamadan önce bir sorun mu var? Bu e-postayı yanıtla, sana yardımcı olalım.

Görüşmek üzere,
ViralRocket ekibi"""},
    "id": {"subject": "Viral di TikTok: rencanamu dengan ViralRocket Pro", "body": """Halo{name},

Mau viral di TikTok? Untuk itulah kami membuat ViralRocket Pro.

Banyak kreator posting tanpa rencana dan berharap berhasil. Dengan Pro, kamu tahu apa yang harus direkam, apa yang harus dikatakan, dan kapan harus posting:

- Ide video yang disesuaikan dengan akunmu
- Skrip siap syuting: kamu tinggal menekan tombol rekam
- Analisis video apa pun, supaya kamu paham kenapa video itu berhasil
- Hashtag yang tepat dan waktu posting terbaikmu
- Analisis lengkap akunmu: apa yang menghambatmu dan cara memperbaikinya

Jadi setiap video yang kamu posting punya peluang lebih besar untuk naik.

Pindah ke Pro di sini:
{pricing}

Punya iPhone? Aplikasi kami juga ada di App Store:
{app}

Kamu bisa membatalkan kapan saja, tanpa ikatan.

Ada pertanyaan sebelum mulai? Balas email ini, kami akan membantumu.

Sampai jumpa,
Tim ViralRocket"""},
    "vi": {"subject": "Viral trên TikTok: kế hoạch của bạn với ViralRocket Pro", "body": """Chào bạn,

Bạn muốn viral trên TikTok? Đó chính là lý do chúng tôi tạo ra ViralRocket Pro.

Nhiều nhà sáng tạo đăng bài theo cảm tính và hy vọng sẽ hiệu quả. Với Pro, bạn biết nên quay gì, nói gì và đăng lúc nào:

- Ý tưởng video dành riêng cho tài khoản của bạn
- Kịch bản sẵn sàng để quay: bạn chỉ cần bấm nút quay
- Phân tích bất kỳ video nào, để hiểu vì sao video đó hiệu quả
- Hashtag phù hợp và giờ đăng tốt nhất của bạn
- Phân tích đầy đủ tài khoản của bạn: điều gì đang cản bạn và cách khắc phục

Nhờ vậy, mỗi video bạn đăng có nhiều cơ hội bứt phá hơn.

Nâng cấp lên Pro tại đây:
{pricing}

Bạn dùng iPhone? Ứng dụng của chúng tôi cũng có trên App Store:
{app}

Bạn có thể hủy bất cứ lúc nào, không ràng buộc.

Có câu hỏi trước khi bắt đầu? Hãy trả lời email này, chúng tôi sẽ giúp bạn.

Hẹn gặp lại bạn,
Đội ngũ ViralRocket"""},
    "ja": {"subject": "TikTokでバズる：ViralRocket Proのご案内", "body": """こんにちは。

TikTokでバズりたいですか？そのために作ったのが、ViralRocket Proです。

多くのクリエイターは、なんとなく投稿して、伸びることを期待しています。Proなら、何を撮るか、何を話すか、いつ投稿するかがわかります。

- あなたのアカウントに合わせた動画のアイデア
- そのまま撮れる台本：あとは録画ボタンを押すだけ
- どんな動画でも分析でき、伸びた理由がわかる
- 最適なハッシュタグと、あなたのベストな投稿時間
- アカウント全体の分析：伸び悩みの原因と改善方法

投稿する動画の一本一本が、伸びるチャンスを高められます。

Proへの登録はこちら：
{pricing}

iPhoneをお使いですか？アプリはApp Storeにもあります：
{app}

いつでも解約できます。縛りはありません。

始める前に質問がありますか？このメールにご返信ください。私たちがお手伝いします。

ViralRocketチーム"""},
    "ar": {"subject": "ViralRocket Pro", "body": """هلا،

تبي الانتشار على TikTok؟ ViralRocket Pro مصمّم لصنّاع TikTok اللي يبغون الانتشار.

خلاص بدون تخمين وش تنشر ومتى تنشر. مع Pro:

- أفكار محتوى مخصّصة لحسابك
- سكربتات جاهزة للتصوير
- تحليل أي فيديو
- اقتراح هاشتاقات وأفضل أوقات النشر
- تحليل حسابك الحقيقي: نقاط القوة ونقاط الضعف، ووش تصلّح

لا تفوّت فرصة انتشار فيديوهاتك.

Pro هنا:
{pricing}

عندك iPhone؟ التطبيق بعد على App Store:
{app}

ألغِ في أي وقت. بدون التزام.

اذا عندك سؤال قبل لا تبدأ، اكتب لنا هنا، واحنا معك ان شاء الله.

ViralRocket""", "english": """Hi,

You want to go viral on TikTok? ViralRocket Pro is designed for TikTok creators who want to go viral.

No more guessing what to post and when to post. With Pro:

- Content ideas made for your account
- Scripts ready to film
- The analysis of any video
- Hashtag suggestions and your best posting times
- The analysis of your real account: strong points, weak points and what to fix

Do not miss the chance for your videos to spread.

Pro is here:
{pricing}

Have an iPhone? The app is also on the App Store:
{app}

Cancel any time. No commitment.

If you have a question before you start, write to us here and we are with you, God willing.

ViralRocket"""},
}
LANGS = tuple(TEMPLATES)
NAME_LANGS = ("en", "fr", "es", "de", "pt", "it", "nl", "pl", "tr", "id")      # vi / ja / ar: no name in the greeting (order, script)
NOT_A_NAME = {"the", "team", "support", "info", "admin", "sales", "contact", "hello", "mr", "mrs", "ms", "dr", "official", "tiktok", "my",
              "iphone", "user", "customer", "service", "studio", "media", "mail", "email", "no", "reply", "viral", "marketing", "app"}


def first_name(display):
    """First name for the greeting, only from a clean "First Last" display name (letters only). Else "": a wrong name is worse than none."""
    words = re.sub(r"\s+", " ", (display or "").strip().strip("\"'")).split(" ")
    if not 2 <= len(words) <= 4 or not all(re.fullmatch(r"[^\W\d_]+(?:[-'’][^\W\d_]+)*\.?", w) for w in words):
        return ""
    w = words[0]
    if not 2 <= len(w) <= 20 or w.endswith(".") or {x.lower() for x in words} & NOT_A_NAME:
        return ""
    return w[0].upper() + (w[1:].lower() if w.isupper() or w.islower() else w[1:])


def render(lang, display_name=""):
    """-> (subject, body) in `lang` (English when we have no text in it). The body is signed; nothing is added to it afterwards."""
    lang = lang if lang in TEMPLATES else "en"
    return TEMPLATES[lang]["subject"], _fill(lang, TEMPLATES[lang]["body"], display_name)


def _fill(lang, text, display_name):
    name = first_name(display_name) if lang in NAME_LANGS else ""
    return (text.replace("{name}", " " + name if name else "").replace("{pricing}", pricing_url(lang)).replace("{app}", APP_URL)
            + "\n" + CONTACT)


def english_of(lang, display_name=""):
    """The English version for Imran's list ("" when the pitch itself is English). The links stay those of the real text."""
    if lang not in TEMPLATES or lang == "en":
        return ""
    return _fill(lang, TEMPLATES[lang].get("english") or TEMPLATES["en"]["body"], display_name)


# ---------- whose language ----------
# a phone signature tells the language of a mail that has (almost) no text of its own
SIGNATURES = (
    ("en", r"sent from my (?:iphone|ipad|samsung|galaxy|android|huawei|mobile|phone)[^\n]*|get outlook for (?:ios|android)[^\n]*"),
    ("fr", r"envoyé (?:de|depuis) mon [^\n]{2,40}|télécharger outlook pour[^\n]*"),
    ("es", r"enviado desde mi [^\n]{2,40}|obtener outlook para[^\n]*"),
    ("pt", r"enviado (?:do|a partir do) meu [^\n]{2,40}"),
    ("de", r"von meinem [^\n]{2,30} gesendet|gesendet von (?:meinem )?[^\n]{2,30}"),
    ("it", r"inviato (?:da|dal mio) [^\n]{2,40}"),
    ("nl", r"verstuurd vanaf mijn [^\n]{2,40}|verzonden vanaf mijn [^\n]{2,40}"),
    ("pl", r"wysłane z [^\n]{2,40}"),
    ("tr", r"[^\n]{2,25}(?:'|’)?(?:um|im|üm|ım)?dan gönderildi"),
    ("id", r"dikirim dari [^\n]{2,40}"),
    ("vi", r"(?:đã )?gửi từ (?:iphone|ipad|điện thoại)[^\n]{0,30}"),
    ("ja", r"iphoneから送信|ipadから送信"),
    ("ar", r"(?:تم الإرسال|أُرسلت|أرسلت|مرسل) من [^\n]{2,40}"),
)
SIGNATURE_RES = tuple((lang, re.compile(p, re.I)) for lang, p in SIGNATURES)
OUR_NAME_RE = re.compile(r"\bviral\s*rocket(?:\.ai)?\b|\binaya\s*flow(?:\.ai)?\b", re.I)      # "Viral Rocket" is our name, not a wish

# "I want to go viral / more views / more followers / grow my account", per language. Order matters: the first hit gives the language.
GOALS = (
    ("fr", r"\b(?:devenir|devient|deviens|être|etre|passer|rendre|faire|percer)\b[^.\n]{0,40}\bviral\w*|\bpercer (?:sur|dans)\b|\bfaire le buzz\b|"
           r"\bplus d(?:e |')\s*(?:vues|abonné|abonne|followers|visibilité|likes)|\b(?:augmenter|développer|faire grandir|grandir|booster)\b[^.\n]{0,30}\b(?:compte|vues|abonnés|tiktok)"),
    ("pt", r"\bviralizar\b[^\n]{0,40}\b(?:no|meus?|minhas?)\b|\b(?:quero|como faço|como faco|consigo)\b[^.\n]{0,30}\bviraliz\w*|\bficar viral\b|"
           r"\bmais (?:visualizações|visualizacoes|seguidores|curtidas|views)\b|\bcrescer (?:no|na|meu|minha)\b"),
    ("es", r"\b(?:hacer(?:me|se|te)?|volver(?:me|se)?|ser|hago|hacen?)\b[^.\n]{0,40}\bviral(?:es)?\b|\bviralizar(?:me|se)?\b|"
           r"\bm[áa]s (?:vistas|visitas|seguidores|visualizaciones|views|likes)\b|\b(?:crecer|hacer crecer)\b[^.\n]{0,20}\b(?:en|mi|cuenta|tiktok)\b"),
    ("it", r"\b(?:diventare|andare|divento|diventa)\b[^.\n]{0,20}\bviral[ei]?\b|\bpi[ùu] (?:visualizzazioni|follower|views|like)|\b(?:crescere|far crescere)\b[^.\n]{0,20}\b(?:su|il|account|profilo)\b"),
    ("de", r"\bviral\s+(?:gehen|gehe|geht|werden|wird)\b|\bmehr (?:aufrufe|follower|views|reichweite|klicks|likes)\b|\b(?:account|kanal|tiktok)\b[^.\n]{0,25}\bwachsen\b"),
    ("nl", r"\bviraal\b|\bviral gaan\b|\bmeer (?:weergaven|volgers|views|kijkers)\b"),
    ("pl", r"\bviral(?:em|a|owy|owe|i)\b|\bwięcej (?:wyświetleń|obserwujących|obserwacji|followersów)|\b(?:rozwinąć|rozkręcić|wybić)\b"),
    ("tr", r"\bviral ol\w*|\bkeşfete? (?:düş|çık)\w*|\bdaha (?:çok|fazla) (?:izlenme|takipçi|görüntülenme)|\b(?:izlenme|takipçi)\w* (?:art|kazan)\w*"),
    ("id", r"\b(?:mau|ingin|pengen|pengin|biar|supaya|agar|cara|gimana|bagaimana)\b[^.\n]{0,40}\b(?:viral|fyp)\b|\b(?:tambah|nambah|menambah|lebih banyak)\b[^.\n]{0,15}\b(?:penonton|pengikut|followers|views)\b"),
    ("vi", r"(?:muốn|làm sao|làm thế nào|cách)[^.\n]{0,40}(?:viral|xu hướng)|tăng (?:view|follow|lượt xem|người theo dõi)"),
    ("ja", r"バズ[らりるれっ]|再生(?:数|回数)|フォロワー"),
    ("ar", r"فايرل|فيرال|ترند|انتشار|انتشر|ينتشر|مشاهدات|متابعين|اكسبلور"),
    ("en", r"\b(?:go|goes|going|get|getting|be|being|become|becoming|went|gone|make|making|blow(?:ing)?)\b(?:\s+[\w'’]+){0,4}\s+viral\b|\bblow(?:ing)? up on tiktok\b|"
           r"\b(?:more|no|low|few|get|gain|zero)\s+(?:tiktok\s+)?(?:views?|followers?|likes|reach|engagement)\b|\bstuck (?:at|on)\b[^.\n]{0,20}\bviews\b|"
           r"\bgrow(?:ing)?\s+(?:my|our|on|a|an)\b[^.\n]{0,20}\b(?:tiktok|account|channel|page|following|followers|audience|profile)\b"),
    ("other", r"вирус|просмотр|подписчик|वायरल|फॉलोअर|وائرل|فالوورز|\bviral (?:kaise|hona|karna|krna|hone)\b"),      # no page in it: English pitch
)
GOAL_RES = tuple((lang, re.compile(p, re.I)) for lang, p in GOALS)
VIRAL_WORD_RE = re.compile(r"\bviral\w{0,4}\b", re.I)
SCRIPT_RES = (("ja", re.compile(r"[぀-ヿ]")), ("ar", re.compile(r"[؀-ۿ]")))
WANT_RE = re.compile(r"\b(?:i|i'm|im|my|me|we|our|how|want|help|je|j'\w+|moi|veux|voudrais|mon|mes|ma|comment|quiero|c[óo]mo|mi|mis|ich|mein\w*|wie|quero|como|meus?|minhas?|"
                     r"voglio|come|mio|miei|ik|mijn|hoe|chcę|jak|mój|moje|nasıl|istiyorum|benim|saya|aku|gimana|bagaimana|mau|tôi|mình)\b|"
                     r"たい|方法|ابغى|أبغى|ابي|أبي|كيف|اريد|أريد|хочу|как|कैसे|کیسے", re.I)

# not a customer: somebody sells / offers / proposes a deal ...
SELLER_RE = re.compile(
    r"\bwe(?:'ll| can| could| will| offer| provide| help| speciali[sz]e| are an?| have helped| guarantee)\b|\bI(?:'ll| can| could| will)? (?:help|offer|provide|speciali[sz]e|boost|promote|grow|manage) (?!my\b|me\b)|"
    r"\bI(?:'m| am) an? (?:seo|marketer|developer|designer|editor|expert|freelancer|agency|consultant|specialist)|\b(?:our|my) (?:service|agency|team|clients?|portfolio|company|newsletter|solution|offer|package)|"
    r"\b(?:grow|boost|promote|help|improve|scale|make|take|get)\s+(?:[\w'’]+\s+){0,2}your\b|\bhelp (?:you|brands|businesses|creators|founders|companies)\b|guest post|backlink|link insertion|\bseo\b|"
    r"\bsponsor|\bunsubscribe|\bwebinar|case stud(?:y|ies)|\b(?:book|schedule) a (?:quick )?(?:call|demo)|\bcollab|\bpartner(?:ship)?\b|\baffiliate|\bambassador|\bcreator program|\bpayouts?\b|\bwork with you\b|"
    r"\binfluencers?\b|\bugc\b|\bpaid (?:pilot|promotion|post|campaign)|\bread more\b|\bsubscribe\b|"
    r"\bnous (?:proposons|offrons|aidons|pouvons)|\bnos services|\bnotre (?:agence|service|équipe|offre)|\bpartenariat|"
    r"\bofrecemos|\bnuestr[oa]s? (?:servicio|agencia|equipo)|\bpodemos ayudar|\bpatrocin|\bcolabora|"
    r"\bwir (?:bieten|helfen|können)|\bunsere? (?:agentur|dienst|service|angebot)|\bkooperation|\bzusammenarbeit|"
    r"\boferecemos|\bnoss[oa]s? (?:serviço|agência|equipe)|\bparceria|\boffriamo|\bnostr[aoi] (?:serviz|agenzia|team)|\bcollabora|"
    r"\boferujemy|\bwspółprac|\biş ?birliği|\bkerja ?sama|hợp tác|\bsamenwerk|\bcolaboração|コラボ|تعاون|اعلان|إعلان", re.I)
# ... or an existing user with a real problem (today's handling: support answer, or Imran for money)
SUPPORT_RE = re.compile(
    r"\blog(?:ged|ging)?[ -]?(?:in|out)\b|\bsign(?:ed|ing)?[ -]?in\b|\bpassword|\bbugs?\b|\berrors?\b|\bcrash|\b(?:not|isn'?t|doesn'?t|does not|stopped) work(?:ing)?\b|\bcan(?:'?t|not) (?:open|access|sign|log|use|load)\b|"
    r"\bcancel|\brefund|\bcharged\b|\bcharge (?:on|from)\b|\bbilling|\binvoice|\bdelete my (?:account|data)|\bmy (?:subscription|payment|order)|\brestore\b[^.\n]{0,15}\bpurchase|\balready (?:paid|bought|subscribed)|\blocked out|"
    r"\bconnexion|\bme connecter|\bmot de passe|\berreur|\bne (?:marche|fonctionne) (?:pas|plus)|\bannuler|\brésili|\brembours|\bfactur|\bsupprimer mon compte|\bmon abonnement|"
    r"\bcontraseña|\biniciar sesión|\bla app no|\bno (?:funciona|abre)\b|\bno puedo (?:entrar|acceder)|\bcancelar|\breembols|\bdevoluci|\beliminar mi cuenta|\bmi suscripci|"
    r"\bpasswort|\bpassword|\banmelde|\beinloggen|\bfehler|\bfunktioniert nicht|\bkündig|\berstatt|\brückerstatt|\brechnung|\bkonto löschen|\bmein abo|"
    r"\bsenha\b|\bnão (?:funciona|abre|consigo (?:entrar|acessar))|\bestorno|\bfatura|\bexcluir minha conta|\bminha assinatura|"
    r"\baccedere|\berrore|\bnon funziona|\bannullare|\bdisdire|\brimbors|\bfattura|\bil mio abbonamento|\bwachtwoord|\binloggen|\bwerkt niet|\bopzeggen|\bterugbetal|\bfactuur|\bmijn abonnement|"
    r"\bhasł|\bzalogow|\bbłąd|\bnie działa|\banulow|\bzwrot|\bmoj[ąae] subskrypc|\bşifre|\bgiriş yap|\bçalışmıyor|\biptal|\bpara iade|\baboneliğim|"
    r"\bkata sandi|\btidak bisa (?:masuk|login|buka)|\bmembatalkan|\bpengembalian dana|mật khẩu|đăng nhập|hủy|hoàn tiền|パスワード|ログイン|エラー|解約|返金|請求|"
    r"كلمة (?:المرور|السر)|تسجيل الدخول|ما يشتغل|إلغاء|الغاء|استرجاع|استرداد|فاتورة|اشتراكي", re.I)
# ... or somebody who says they already pay / already have Pro: support, never a sales mail. "What do Pro users get?" and "if I pay" are not.
_PLAN = r"(?:pro|elite|premium)\b"
PAYING_RE = re.compile(
    r"\b(?:i'?m|i am|we'?re|we are|as)\s+(?:(?:already|currently|now)\s+)?(?:an?\s+)?(?:(?:viral ?rocket)\s+)?(?:pro|elite|premium|paying|paid)\s+(?:user|member|subscriber|customer|client)\b|"
    r"\b(?:i'?m|i am|we'?re|we are)\s+(?:already\s+)?(?:on|using|subscribed to)\s+(?:the\s+|your\s+)?(?:viral ?rocket\s+)?" + _PLAN + r"|"
    r"\b(?:i|we)(?:'ve| have)?\s+(?:already\s+|just\s+)?(?:paid|subscribed|bought|purchased|upgraded)\b|\b(?:i|we)\s+already\s+pay\b|(?<!if )(?<!do )(?<!can )(?<!should )(?<!when )(?<!before )\bi pay (?:for|you|every|monthly)\b|"
    r"\b(?:i|we)(?:'ve| have)?\s+(?:already\s+)?(?:have|got|use)\s+(?:the\s+|your\s+|a\s+)?(?:viral ?rocket\s+)?" + _PLAN + r"|\b(?:my|our)\s+" + _PLAN + r"|"
    r"\bje suis (?:déjà |deja )?(?:un |une )?(?:abonnée?|cliente?|membre|utilisat\w+)[^.\n]{0,12}\b(?:pro\b|elite|premium|payant)|\bdéjà abonné|\bje suis (?:déjà )?(?:en|sur|chez) (?:viral ?rocket )?" + _PLAN + r"|"
    r"\bj['’]ai (?:déjà |deja )?(?:payé|souscrit|acheté)|\bj['’]ai (?:déjà |deja )?(?:le |un )?(?:compte |plan |abonnement )?" + _PLAN + r"|\bmon (?:compte|plan|abonnement) " + _PLAN + r"|\bje pai?e déjà|"
    r"\b(?:ya )?soy (?:usuari|client|miembro|suscriptor)\w*[^.\n]{0,12}\b(?:pro\b|premium|de pago)|\bya (?:tengo|pago|pagué|compré|soy)\b[^.\n]{0,15}\b(?:pro\b|elite|premium|plan)|\bhe pagado|\b(?:tengo|uso) (?:el |la |un |una )?(?:plan |cuenta |versión )?" + _PLAN + r"|\bmi (?:cuenta|plan) " + _PLAN + r"|"
    r"\bich bin (?:schon |bereits )?(?:ein |eine )?(?:pro|premium|zahlende\w*)[- ]?(?:nutzer|kund|mitglied|abonnent)|\bich (?:habe|nutze) (?:schon |bereits |das |den )*(?:viral ?rocket )?" + _PLAN + r"|\bich zahle (?:schon|bereits)|\bich habe[^.\n]{0,25}\b(?:bezahlt|abonniert|gekauft)|\bmein\w* (?:pro|elite|premium)\b|"
    r"\b(?:já )?sou (?:assinante|usuári|client|membro)\w*[^.\n]{0,12}\b(?:pro\b|premium|pagante)|\bjá (?:tenho|pago|paguei|assino|assinei)\b|\btenho o (?:plano )?" + _PLAN + r"|\b(?:minha conta|meu plano) " + _PLAN + r"|"
    r"\bsono (?:già )?(?:un |una )?(?:utente|cliente|abbonat\w)[^.\n]{0,8}\b(?:pro\b|premium|pagante)|\bgià abbonat|\bho (?:già )?(?:pagato|acquistato|comprato|(?:il )?(?:piano )?" + _PLAN + r")|\bil mio (?:account|piano) " + _PLAN + r"|"
    r"\bik ben (?:al )?(?:een )?(?:pro|premium|betalende)[- ]?(?:gebruiker|klant|lid|abonnee)|\bik heb (?:al )?(?:betaald|(?:een )?" + _PLAN + r")|\bik betaal al\b|\bmijn " + _PLAN + r"|"
    r"\bmam (?:już )?(?:konto |plan |wersję )?" + _PLAN + r"|\bjestem (?:już )?(?:użytkowni|klient|subskryb)\w*[^.\n]{0,8}\bpro\b|\bzapłacił|\bzaten pro\b|\bpro (?:üye|kullanıc|abone)\w*(?:yim|yım)|\bpro kullanıyorum|\bödeme yaptım|\bsatın aldım|"
    r"\b(?:saya|aku) (?:sudah|udah)[^.\n]{0,20}\b(?:pro\b|bayar|berlangganan|langganan)|\b(?:akun|paket) pro (?:saya|aku)|(?:đã|đang) (?:mua|trả|đăng ký|dùng)[^.\n]{0,20}\bpro\b|"
    r"(?:pro|プロ|有料)(?:会員|ユーザー|プラン)(?:です|に加入|を使|を契約)|課金して|(?:انا|أنا) مشترك|اشتركت في|دفعت|عندي (?:حساب )?(?:pro|برو)", re.I)
# automatic sending waits for Imran on any money word, in every language we write (English money words: founder.MONEY_RE)
PRICE_RE = re.compile(r"[$£€¥₺﷼]|\bprix\b|\bcombien\b|\btarif|\bpayer\b|\bprecio|\bcu[áa]nto (?:cuesta|vale|es)|\bpagar\b|\bpreis|\bkostet?\b|\bkosten\b|\bbezahl|\bpreço|\bquanto custa|\bprezzo|\bquanto costa|\bpagare\b|"
                      r"\bprijs|\bbetalen\b|\bcen[aęy]\b|\bkosztuje|\bfiyat|\bkaç para|\büc?ret|\bharga|\bberapa\b|\bbayar|giá\b|bao nhiêu|料金|値段|いくら|سعر|السعر|بكم|كم سعر|\brabatt|\bremise\b|\bdescuento|\bdesconto|\bsconto|\bkorting|\bindirim", re.I)
OK_LINK_RE = re.compile(r"https?://(?:[\w-]+\.)*(?:tiktok\.com|instagram\.com|youtube\.com|youtu\.be|snapchat\.com|viralrocket\.ai|inayaflow\.ai|apple\.com|aka\.ms)(?=[/\s?#]|$)\S*", re.I)
ANY_LINK_RE = re.compile(r"https?://\S+|\bwww\.\S+", re.I)


def clean(text):
    """Their words only: tags, links, phone signatures and our own product name out."""
    t = html.unescape(text or "")
    t = re.sub(r"(?is)<(style|script|head)\b.*?</\1>", " ", t)
    t = re.sub(r"<[^>]{1,2000}>", " ", t)
    for _lang, rx in SIGNATURE_RES:
        t = rx.sub(" ", t)
    t = ANY_LINK_RE.sub(" ", t)
    return re.sub(r"[ \t\r\xa0]+", " ", OUR_NAME_RE.sub(" ", t)).strip()


def support_ask(text):
    return bool(SUPPORT_RE.search(text or ""))


def pays_already(text):
    """They say they already pay / already have Pro."""
    return bool(PAYING_RE.search((text or "").replace("\u2019", "'")))


def customer_rule(subject, body=""):
    """True for a short mail of a person who wants to go viral / grow / get views, in any language, also one word or only a subject.
    body=None: only the subject is known (then it must also speak of the writer, or be one or two words).
    Never true for a seller, a deal, a support question or a mail with somebody's link in it. The caller has already dropped bulk,
    automated and platform mail."""
    raw = (subject or "") + "\n" + (body or "")
    if ANY_LINK_RE.search(OK_LINK_RE.sub(" ", html.unescape(raw))):
        return False
    text = clean(raw)
    n = len(text.split())
    if not text or n > MAX_CUSTOMER_WORDS or SELLER_RE.search(text) or SUPPORT_RE.search(text):
        return False
    goal = any(rx.search(text) for _lang, rx in GOAL_RES)
    if not goal and not (n <= 12 and VIRAL_WORD_RE.search(text)):
        return False
    return body is not None or n <= 2 or bool(WANT_RE.search(text))


def language(subject, body, model_lang=""):
    """The language of the pitch. The model's word counts, except on a mail with almost no text of its own, where a phone signature knows
    better. A language we have no page in = English."""
    raw = html.unescape((subject or "") + "\n" + (body or ""))
    text = clean(raw)
    signed = next((lang for lang, rx in SIGNATURE_RES if rx.search(raw)), "")
    if signed and signed != "en" and len(text.split()) <= 3:
        return signed
    m = re.match(r"[a-z]{2}(?![a-z])", (model_lang or "").strip().lower())
    if m:
        return m.group(0) if m.group(0) in TEMPLATES else "en"
    hit = next((lang for lang, rx in GOAL_RES if rx.search(text)), "")
    if hit:
        return hit if hit in TEMPLATES else "en"
    return next((lang for lang, rx in SCRIPT_RES if rx.search(text)), signed or "en")


# ---------- checks ----------
# "never the free analysis": a link to /analyze or the words "free analysis / free report" in the languages of the site
FREE_PUSH_RE = re.compile(
    r"/analyze\b|\bfree\b(?:[\w '’-]{0,40})\b(?:analy[sz]is|analy[sz]er|report|audit|check-?up)\b|\b(?:analy[sz]is|analy[sz]er|report|audit)\b[\w '’-]{0,25}\b(?:free|no cost)\b|\banaly[sz]e\b[^.\n]{0,40}\bfor free\b|"
    r"\banalyse\b[^.\n]{0,30}\bgratuit|\bgratuit\w*[^.\n]{0,20}\banalys|\ban[áa]lisis\b[^.\n]{0,30}\bgrat|\bgratis\b[^.\n]{0,20}\ban[áaà]l|\bkostenlos\w*[^.\n]{0,20}\banalys|\ban[áaà]lis[ei]\b[^.\n]{0,30}\bgr[áa]t|"
    r"\banalyse\b[^.\n]{0,20}\bgratis|\bdarmow\w+[^.\n]{0,20}\banaliz|\bücretsiz[^.\n]{0,20}\banaliz|phân tích[^.\n]{0,30}miễn phí|無料[^。\n]{0,8}分析|تحليل[^.\n]{0,20}مجان", re.I)
PROMISE_RE = re.compile(r"\bguarante|\bgaranti|\bgarantie|\bpromise|\byou will go viral|\bvous serez viral|\bvas a ser viral", re.I)
FIRST_SINGULAR = {                                        # per language: Dutch "je" = you, French "je" = I
    "en": r"\b(?:I|me|my|mine|myself)\b", "fr": r"\b(?:je|mon|ma|mes|moi)\b|\bj['’]", "es": r"\b(?:yo|mi|mis|me)\b", "de": r"\b(?:ich|mir|mich|mein\w*)\b",
    "pt": r"\b(?:eu|meus?|minhas?)\b", "it": r"\b(?:io|mio|mia|miei)\b", "nl": r"\b(?:ik|mijn|mij)\b", "pl": r"\b(?:ja|mój|moja|moje|mnie)\b",
    "tr": r"\b(?:ben|benim|bana)\b", "id": r"\b(?:saya|aku)\b", "vi": r"\b(?:tôi)\b(?<!chúng tôi)", "ja": r"私(?!たち)", "ar": r"\bانا\b|\bأنا\b"}


def check(body, lang):
    """The last look before a pitch goes on the list or out. None = ok, else the reason. Give it the text WITHOUT the first name
    (render(lang)[1]): Mia, Ben or Mine are names, not "my" or "I"."""
    urls = re.findall(r"https?://\S+", body or "")
    if urls != [pricing_url(lang), APP_URL]:
        return "the two links are not website first, then app"
    if re.search(r"\d", re.sub(r"https?://\S+", "", body)) or re.search(r"[$£€¥]", body):
        return "a number or a price"
    if FREE_PUSH_RE.search(body):
        return "the free analysis"
    if PROMISE_RE.search(body):
        return "a promise of results"
    if re.search(FIRST_SINGULAR[lang], body, 0 if lang == "en" else re.I):
        return "first person singular (company voice: we)"
    if "{" in body or "inayaflow" in body.lower().replace(CONTACT, ""):
        return "an open field or the old name"
    return None


def drop_free_push(text):
    """(text without the sentences that push the free analysis, True when something was taken out). A lead-in that ends with ":" right in
    front of a removed sentence goes too."""
    if not FREE_PUSH_RE.search(text or ""):
        return text, False
    parts = re.split(r"((?<=[.!?。？！])\s+|\n+)", text)
    keep = []
    for i in range(0, len(parts), 2):
        gap = parts[i + 1] if i + 1 < len(parts) else ""
        if FREE_PUSH_RE.search(parts[i]):
            if keep and keep[-1][0].rstrip().endswith((":", "：")):
                keep.pop()
            continue
        keep.append((parts[i], gap))
    return re.sub(r"\n{3,}", "\n\n", "".join(a + b for a, b in keep)).strip(), True


def is_pitch(text):
    """One of our earlier mails already carries the Pro pitch (both links)."""
    return APP_URL in (text or "") and "/pricing" in (text or "")


# ---------- Imran's list ----------
SECTION = "## CUSTOMERS: Pro pitch drafts, waiting for Imran's yes (newest first)"
SECTION_END = "<!-- end of customer drafts -->"
MAX_ON_LIST = 10


def person_id(addr):
    """A short code for one sender (no address in the lists): a 2nd mail of the same person never gets a 2nd draft."""
    return hashlib.sha1((addr or "").strip().lower().encode("utf-8")).hexdigest()[:10]


def waiting(list_text, addr):
    return ("person %s)" % person_id(addr)) in (list_text or "")


def _split(text):
    """-> (text before the customer section, [draft blocks], text after it)."""
    if SECTION not in text or SECTION_END not in text:
        return text, [], ""
    a, b = text.index(SECTION), text.index(SECTION_END)
    return text[:a], [x.strip() + "\n" for x in re.split(r"(?m)^(?=### )", text[a + len(SECTION):b]) if x.strip()], text[b + len(SECTION_END):].lstrip("\n")


def on_list(list_text, addr):
    """True when a draft for this address stands on Imran's list right now."""
    return any(waiting(b.split("\n", 1)[0], addr) for b in _split(list_text or "")[1])


def list_row(stamp, dom, addr, lang, why, summary):
    return "| %s | %s | CUSTOMER | %s (%s), draft waiting (person %s): %s |" % (stamp, dom, why, lang, person_id(addr), summary)


def drop_answered(text, sent_times):
    """Imran's list without the drafts of people we have written to after their mail. sent_times = {address: time of our newest mail}.
    Their table row stays, marked "answered". A draft whose time cannot be read stays."""
    before, blocks, after = _split(text or "")
    newest = {person_id(a): ts for a, ts in (sent_times or {}).items()}
    keep, gone = [], []
    for b in blocks:
        m = re.match(r"### [^\n]*; their mail: (\d{4}-\d\d-\d\d \d\d:\d\d) UTC; person ([0-9a-f]{10})\)", b)
        got = datetime.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M").replace(tzinfo=datetime.timezone.utc).timestamp() if m else 0
        if m and newest.get(m.group(2), 0) >= got + 60:                 # + 60: the list only holds the minute
            gone.append(m.group(2))
        else:
            keep.append(b)
    if not gone:
        return text
    out = before + (_section(keep) if keep else "") + after
    for pid in gone:
        out = out.replace("draft waiting (person %s)" % pid, "answered (person %s)" % pid)
    return out


def _section(blocks):
    return SECTION + "\n\n" + "\n".join(b.strip() + "\n" for b in blocks) + "\n" + SECTION_END + "\n\n"


def draft_block(stamp, dom, addr, lang, why, body, english, received="", subject=""):
    head = "### %s - %s (CUSTOMER; %s; %s%s; person %s)" % (stamp, dom, lang.upper(), why, "; their mail: " + received if received else "", person_id(addr))
    text = head + "\n\n" + ("Subject: %s\n\n" % subject if subject else "") + body.strip() + "\n"
    if english:
        text += "\n**In English (for Imran, not sent):**\n\n" + english.strip() + "\n"
    return text


def put_on_top(text, header, blocks, rows):
    """`blocks` (full drafts) and `rows` (table lines) go to the TOP of Imran's list; everything that was there stays below.
    The drafts section keeps the newest MAX_ON_LIST (all of them stay in email_replier_drafts.md)."""
    before, old, after = _split(text or header)
    text = before + after
    m = re.search(r"(?m)^\|\s*:?-{2,}.*\n?", text)                 # new rows right under the first table's divider line
    if m and rows:
        text = text[:m.end()].rstrip("\n") + "\n" + "\n".join(rows) + "\n" + text[m.end():]
    all_blocks = (list(blocks) + old)[:MAX_ON_LIST]
    if all_blocks:
        title, _nl, rest = text.partition("\n") if text.startswith("#") else ("# For Imran", "", text)
        text = title + "\n\n" + _section(all_blocks) + rest.lstrip("\n")
    return text
