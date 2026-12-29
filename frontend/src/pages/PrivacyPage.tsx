/**
 * Static Privacy Policy, in both of the site's languages, as plain JSX for
 * the same reason as TermsPage.
 *
 * It describes what the code really does, so a change to any of these
 * needs a change here too: a new service that receives user data
 * (email.py, translation.py, hosting), which countries' content may go to
 * Gemini (ai_region.py), a new cookie or localStorage key,
 * a new personal field in models.py, or how long something is kept.
 */
import type { ReactNode } from "react";
import { Alert } from "react-bootstrap";
import { useTranslation } from "react-i18next";
import MailLink from "../components/ContactLink";
import { isRtl } from "../i18n";

/** Notice of the next change to this policy, posted at least 14 days ahead
 * as section 12 promises. The text that replaces it goes live together with
 * account deletion. */
function UpcomingChange({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Alert variant="info">
      <h2 className="h5">{title}</h2>
      {children}
    </Alert>
  );
}

function PrivacyEnglish() {
  return (
    <>
      <h1 className="mb-1">Yarnboard – Privacy Policy</h1>
      <p className="text-muted mb-4">Last updated: 28 December 2026</p>

      <UpcomingChange title="A change to this policy from 15 January 2027">
        <p>You will be able to delete your account yourself, on a new Account page.</p>
        <p className="mb-0">
          Patterns you shared or published will then be offered, without your username, to the
          people you shared them with or to the site's administrators, for 30 days. They will be
          notified, and may keep the pattern. Patterns nobody keeps will be deleted. If you don't
          want a pattern passed on, delete it before you delete your account.
        </p>
      </UpcomingChange>

      <h2 className="h4 mt-4">In short</h2>
      <ul>
        <li>We keep what the site needs to work: your account, your patterns and your progress.</li>
        <li>We don't sell your information, show ads or use analytics trackers.</li>
        <li>Your patterns are private until you share or publish them.</li>
        <li>
          Photo reading and translation send that content to outside AI services. Which ones depends
          on your country.
        </li>
        <li>You can ask us for a copy of your information, or to correct or delete it.</li>
      </ul>

      <h2 className="h4 mt-4">1. Who we are</h2>
      <p>
        1.1. Yarnboard (www.yarnboard.net) is operated by Mor Karniely, in Israel ("we" or "us"),
        who is responsible for the information described here. Contact: <MailLink />.
      </p>
      <p>
        1.2. This policy is part of the Terms of Use. It is published in Hebrew and English. If the
        two versions differ, the Hebrew version prevails.
      </p>

      <h2 className="h4 mt-4">2. What we collect</h2>
      <ul>
        <li>
          <strong>Account:</strong> your username, email address and password. The password is
          stored only as a one-way hash, so we can't read it.
        </li>
        <li>
          <strong>Signing in with Google, Apple or Microsoft</strong> (where the site offers it):
          that company gives us your email address, your name and its ID for your account, and we
          keep them. An account you open this way has no password. The name is optional: you can
          change or remove it when you open the account. We never show it to other users. We don't
          keep your photo or other details. Apple also lets you hide your email address and give us
          a forwarding address instead.
        </li>
        <li>
          <strong>Patterns you add:</strong> text, links, photos, charts, tags and translations. We
          remove hidden details, such as location, from photos before saving them.
        </li>
        <li>
          <strong>Your activity on patterns:</strong> steps you ticked, chart squares you marked,
          when you last updated them, patterns you saved, Stitch Fiddle links, and who you shared
          patterns with.
        </li>
        <li>
          <strong>Notifications:</strong> your notifications, your settings, and whether you asked
          for product update emails.
        </li>
        <li>
          <strong>Technical information:</strong> your IP address, the country it points to, browser
          type, and the pages and times of requests. It appears in our hosting providers' logs. We
          use the IP address to block abuse, and the country to choose an AI service (see 5.2).
          Error logs may also include an email address or a pattern's link.
        </li>
        <li>
          <strong>Messages:</strong> what you write when you email us.
        </li>
      </ul>
      <p>
        We also count errors and sign-ups per hour. These counts don't identify anyone. Patterns may
        include the name of their designer, taken from the source.
      </p>
      <p>
        You are not legally required to give us any information. Without a username and email
        address, though, and either a password or one of the sign-ins above, we can't open an
        account for you.
      </p>

      <h2 className="h4 mt-4">3. Why we use it</h2>
      <ul>
        <li>
          <strong>To provide the service you asked for:</strong> your account, saving and tracking
          patterns, sharing, reading photos, translation and service emails.
        </li>
        <li>
          <strong>To keep the site safe and working</strong>, which is our legitimate interest:
          preventing abuse and fixing errors.
        </li>
        <li>
          <strong>To send product updates</strong>, only if you turned them on. You can stop at any
          time from the link in every email or in Notification settings.
        </li>
        <li>
          <strong>To meet legal obligations</strong>, when the law requires it.
        </li>
      </ul>
      <p>
        If you live in the European Union or the United Kingdom, the legal bases for these uses are,
        in the same order: our contract with you, our legitimate interests, your consent, and our
        legal obligations.
      </p>
      <p>We don't make automated decisions about you.</p>

      <h2 className="h4 mt-4">4. Who can see your patterns</h2>
      <ul>
        <li>
          <strong>Private</strong> (the default): only you, and the site's administrators when they
          need to run the site or handle a problem.
        </li>
        <li>
          <strong>Shared:</strong> also the people you chose. They see your username, and get an
          email or a notification.
        </li>
        <li>
          <strong>Published:</strong> anyone, including people without an account and search
          engines, together with your username. You can unpublish at any time, but copies others
          already made may remain.
        </li>
      </ul>
      <p>Your email address is never shown to other users.</p>

      <h2 className="h4 mt-4">5. Services that receive information</h2>
      <p>We use these companies to run the site. Each one gets only what its task needs.</p>
      <div className="table-responsive">
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Company</th>
              <th scope="col">What for</th>
              <th scope="col">What it receives</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>Cloudflare</td>
              <td>Delivering and protecting the site</td>
              <td>All traffic to the site, including IP addresses</td>
            </tr>
            <tr>
              <td>Render</td>
              <td>Running our server</td>
              <td>Everything you send to the site</td>
            </tr>
            <tr>
              <td>Neon</td>
              <td>Our database</td>
              <td>Accounts, patterns and progress</td>
            </tr>
            <tr>
              <td>Resend</td>
              <td>Sending emails</td>
              <td>Your email address and the email's content</td>
            </tr>
            <tr>
              <td>Groq</td>
              <td>Reading photos and translating</td>
              <td>The photos or pattern text</td>
            </tr>
            <tr>
              <td>Google (Gemini)</td>
              <td>The same, when Groq can't do it. Not used in some countries (see 5.2)</td>
              <td>The photos or pattern text</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p>
        5.1. <strong>AI services.</strong> Content goes to them when you ask us to read photos or
        translate a pattern. If you edit a pattern that already has a translation, the changed lines
        are sent too. We don't send your name or email address with it. Please don't upload photos
        that show people or personal details.
      </p>
      <p>
        5.2. <strong>Which AI service is used depends on where you are:</strong>
      </p>
      <ul>
        <li>
          <strong>
            European Economic Area (the EU, Iceland, Liechtenstein and Norway), the United Kingdom
            and Switzerland:
          </strong>{" "}
          only Groq. It is the same if we can't tell which country you are in.
        </li>
        <li>
          <strong>Everywhere else, including Israel:</strong> Groq first. If Groq can't do it, the
          content goes to Google (Gemini).
        </li>
      </ul>
      <ul>
        <li>
          <strong>Groq</strong> may keep the content for up to 30 days to look into faults or abuse.
        </li>
        <li>
          <strong>Google</strong> may use the content to improve its products, and people working
          for it may read it. We use its free plan, which works this way.
        </li>
      </ul>
      <p>
        5.3. Cloudflare estimates your country from your IP address each time you make a request. We
        don't save it. It can be wrong, for example if you use a VPN. What counts is where the
        person making the request is. So if you share or publish a pattern, and someone in another
        country translates it, its text may go to Google.
      </p>
      <p>
        5.4. <strong>Images from other sites.</strong> A pattern saved from a link may show a photo
        that loads from the original site. That site then receives your IP address, as if you had
        visited it.
      </p>
      <p>
        5.5. <strong>Links.</strong> Other sites we link to, such as Buy Me a Coffee and Stitch
        Fiddle, have their own privacy policies.
      </p>
      <p>
        5.6. We may also pass on information when the law requires it, or to protect our rights or
        someone's safety. We never sell it.
      </p>
      <p>
        5.7. <strong>Signing in with Google, Apple or Microsoft.</strong> If you choose this, you
        sign in on that company's own page. It learns that you use Yarnboard and when you signed in,
        and receives technical information such as your IP address. Its own privacy policy applies.
        We don't send it your patterns or your activity on the site.
      </p>

      <h2 className="h4 mt-4">6. Where information is kept</h2>
      <p>
        These companies may keep information outside your country, including in the United States
        and the European Union. Privacy laws there may differ from yours. We rely on the companies'
        data protection terms to keep it protected.
      </p>

      <h2 className="h4 mt-4">7. Cookies and browser storage</h2>
      <p>We use only what the site needs to work. There are no advertising or analytics cookies.</p>
      <ul>
        <li>
          <strong>Login cookie:</strong> keeps you logged in. It ends when you close the browser.
          With "Remember me" it lasts 30 days, renewed while you use the site, for up to 180 days.
        </li>
        <li>
          <strong>Sign-in cookies:</strong> used only when you sign in with Google, Apple or
          Microsoft. One lasts up to 15 minutes, while you are on that company's page. The other
          lasts up to 30 minutes and holds your email address, name and account ID until you finish
          signing up.
        </li>
        <li>
          <strong>Cloudflare security cookies:</strong> Cloudflare may set these to tell people from
          bots.
        </li>
        <li>
          <strong>Storage in your browser:</strong> your language, chart zoom, row counters,
          materials you ticked, whether you were logged in, and, if you use the site without an
          account, your progress. It stays on your device, except that progress on pattern steps
          moves into your account if you sign up. You can clear it in your browser's settings.
        </li>
      </ul>

      <h2 className="h4 mt-4">8. How long we keep it</h2>
      <ul>
        <li>
          <strong>Account, patterns, progress and notifications:</strong> as long as your account
          exists. You can delete a pattern yourself at any time.
        </li>
        <li>
          <strong>After you ask us to delete your account:</strong> we delete it, with its patterns
          and progress, within 30 days. Backups may hold a copy for up to 30 more days.
        </li>
        <li>
          <strong>Server logs:</strong> up to 30 days.
        </li>
        <li>
          <strong>Emails:</strong> messages you send us are kept as long as needed to handle them.
        </li>
      </ul>
      <p>We may keep specific information longer if the law requires it.</p>

      <h2 className="h4 mt-4">9. Your rights</h2>
      <p>You can ask us to:</p>
      <ul>
        <li>show you the information we hold about you, or send you a copy;</li>
        <li>correct information that is wrong;</li>
        <li>delete your account and information;</li>
        <li>limit or stop a use of your information that you object to;</li>
        <li>give you your information in a common file format, to take to another service.</li>
      </ul>
      <p>
        Write to <MailLink /> from the email address of your account. We will answer within 30 days,
        free of charge. Where the law allows us to refuse a request, we will explain why.
      </p>
      <p>
        You can also complain to the Privacy Protection Authority in Israel or, if you live in the
        European Union or the United Kingdom, to your local data protection authority.
      </p>

      <h2 className="h4 mt-4">10. Security</h2>
      <p>
        The connection to the site is encrypted, passwords are stored as hashes, and access to the
        database is limited. No site is completely secure. If a serious incident affects your
        information, we will notify you and the authorities as the law requires.
      </p>

      <h2 className="h4 mt-4">11. Age</h2>
      <p>
        The site is for people aged 18 or over. A parent or guardian may open an account for their
        child, as set out in the Terms of Use. If you think a child gave us information without
        permission, write to us and we will delete it.
      </p>

      <h2 className="h4 mt-4">12. Changes to this policy</h2>
      <p>
        We may update this policy. We will post a material change on the site or send it by email at
        least 14 days before it takes effect.
      </p>
    </>
  );
}

function PrivacyHebrew() {
  return (
    <>
      <h1 className="mb-1">מדיניות פרטיות – Yarnboard</h1>
      <p className="text-muted mb-4">עודכן לאחרונה: 28 בדצמבר 2026</p>

      <UpcomingChange title="שינוי במדיניות החל מ-15 בינואר 2027">
        <p>תוכלו למחוק את החשבון בעצמכם, בעמוד חדש בשם "החשבון שלי".</p>
        <p className="mb-0">
          דוגמיות ששיתפתם או פרסמתם יוצעו אז, ללא שם המשתמש שלכם, למי ששיתפתם איתו או למנהלי האתר,
          למשך 30 יום. הם יקבלו התראה ויוכלו לשמור את הדוגמית. דוגמיות שאיש לא שמר יימחקו. אם אינכם
          רוצים שדוגמית תעבור לאחרים, מחקו אותה לפני מחיקת החשבון.
        </p>
      </UpcomingChange>

      <h2 className="h4 mt-4">בקצרה</h2>
      <ul>
        <li>אנחנו שומרים את מה שדרוש להפעלת האתר: החשבון, הדוגמיות וההתקדמות שלכם.</li>
        <li>אנחנו לא מוכרים את המידע שלכם, לא מציגים פרסומות ולא משתמשים בכלי מעקב וניתוח.</li>
        <li>הדוגמיות שלכם פרטיות עד שאתם משתפים או מפרסמים אותן.</li>
        <li>
          קריאת תמונות ותרגום שולחים את התוכן הזה לשירותי בינה מלאכותית חיצוניים, לפי המדינה שלכם.
        </li>
        <li>אפשר לבקש מאיתנו עותק של המידע שלכם, או לבקש לתקן או למחוק אותו.</li>
      </ul>

      <h2 className="h4 mt-4">1. מי אנחנו</h2>
      <p>
        1.1. האתר Yarnboard (www.yarnboard.net) מופעל בישראל על ידי מור קרניאלי (להלן: "אנחנו"),
        בעלת השליטה במידע המתואר כאן. ליצירת קשר: <MailLink />.
      </p>
      <p>
        1.2. מדיניות זו היא חלק מתקנון השימוש. היא מתפרסמת בעברית ובאנגלית. אם יש הבדל בין הגרסאות,
        הגרסה העברית קובעת.
      </p>

      <h2 className="h4 mt-4">2. איזה מידע אנחנו אוספים</h2>
      <ul>
        <li>
          <strong>חשבון:</strong> שם משתמש, כתובת דוא"ל וסיסמה. הסיסמה נשמרת רק כגיבוב חד-כיווני
          (hash), ולכן איננו יכולים לקרוא אותה.
        </li>
        <li>
          <strong>כניסה עם Google, Apple או Microsoft</strong> (כשהאתר מציע אותה): החברה מוסרת לנו
          את כתובת הדוא"ל שלכם, את שמכם ואת המזהה של החשבון שלכם אצלה, ואנחנו שומרים אותם. לחשבון
          שנפתח כך אין סיסמה. השם אינו חובה: אפשר לשנות או למחוק אותו בעת פתיחת החשבון. לעולם לא
          נציג אותו למשתמשים אחרים. איננו שומרים את התמונה שלכם או פרטים אחרים. Apple גם מאפשרת
          להסתיר את כתובת הדוא"ל ולמסור לנו במקומה כתובת להעברת הודעות.
        </li>
        <li>
          <strong>דוגמיות שהוספתם:</strong> טקסט, קישורים, תמונות, תרשימים, תגיות ותרגומים. לפני
          שמירת תמונה אנחנו מסירים ממנה פרטים נסתרים, כמו מיקום.
        </li>
        <li>
          <strong>הפעילות שלכם בדוגמיות:</strong> שלבים שסימנתם, משבצות שסימנתם בתרשים, מתי עדכנתם
          אותם לאחרונה, דוגמיות ששמרתם, קישורי Stitch Fiddle, ועם מי שיתפתם דוגמיות.
        </li>
        <li>
          <strong>התראות:</strong> ההתראות שלכם, ההגדרות שלכם, והאם ביקשתם לקבל עדכוני מוצר בדוא"ל.
        </li>
        <li>
          <strong>מידע טכני:</strong> כתובת IP, המדינה שהיא מצביעה עליה, סוג הדפדפן, והדפים והמועדים
          של הבקשות. המידע מופיע ביומני הרישום של ספקי האחסון שלנו. אנחנו משתמשים בכתובת ה-IP כדי
          לחסום שימוש לרעה, ובמדינה כדי לבחור שירות בינה מלאכותית (ראו 5.2). יומני שגיאות עשויים
          לכלול גם כתובת דוא"ל או קישור לדוגמית.
        </li>
        <li>
          <strong>פניות:</strong> מה שאתם כותבים לנו בדוא"ל.
        </li>
      </ul>
      <p>
        אנחנו גם סופרים שגיאות והרשמות לפי שעה. הספירה אינה מזהה איש. דוגמיות עשויות לכלול את שם
        המעצבים שלהן, כפי שהופיע במקור.
      </p>
      <p>
        אין חובה חוקית למסור לנו מידע. עם זאת, בלי שם משתמש וכתובת דוא"ל, ובלי סיסמה או אחת מדרכי
        הכניסה שלמעלה, לא נוכל לפתוח לכם חשבון.
      </p>

      <h2 className="h4 mt-4">3. למה אנחנו משתמשים במידע</h2>
      <ul>
        <li>
          <strong>כדי לתת את השירות שביקשתם:</strong> החשבון, שמירת דוגמיות ומעקב אחריהן, שיתוף,
          קריאת תמונות, תרגום והודעות דוא"ל על השירות.
        </li>
        <li>
          <strong>כדי לשמור על אתר בטוח ותקין</strong>, שזה אינטרס לגיטימי שלנו: מניעת שימוש לרעה
          ותיקון תקלות.
        </li>
        <li>
          <strong>כדי לשלוח עדכוני מוצר</strong>, רק אם הפעלתם אותם. אפשר להפסיק בכל עת בקישור שבכל
          הודעה או בהגדרות ההתראות.
        </li>
        <li>
          <strong>כדי לקיים חובות חוקיות</strong>, כשהחוק דורש זאת.
        </li>
      </ul>
      <p>
        אם אתם גרים באיחוד האירופי או בבריטניה, הבסיסים החוקיים לשימושים האלה הם, לפי אותו סדר:
        החוזה בינינו, האינטרסים הלגיטימיים שלנו, ההסכמה שלכם והחובות החוקיות שלנו.
      </p>
      <p>אנחנו לא מקבלים עליכם החלטות אוטומטיות.</p>

      <h2 className="h4 mt-4">4. מי יכול לראות את הדוגמיות שלכם</h2>
      <ul>
        <li>
          <strong>פרטית</strong> (ברירת המחדל): רק אתם, וכן מנהלי האתר כשהדבר נדרש להפעלת האתר או
          לטיפול בבעיה.
        </li>
        <li>
          <strong>משותפת:</strong> גם מי שבחרתם. הם רואים את שם המשתמש שלכם ומקבלים הודעת דוא"ל או
          התראה.
        </li>
        <li>
          <strong>מפורסמת:</strong> כל אחד, כולל מי שאין לו חשבון ומנועי חיפוש, יחד עם שם המשתמש
          שלכם. אפשר לבטל את הפרסום בכל עת, אבל עותקים שאחרים כבר שמרו עשויים להישאר.
        </li>
      </ul>
      <p>כתובת הדוא"ל שלכם לעולם אינה מוצגת למשתמשים אחרים.</p>

      <h2 className="h4 mt-4">5. שירותים שמקבלים מידע</h2>
      <p>אנחנו נעזרים בחברות האלה כדי להפעיל את האתר. כל אחת מקבלת רק את מה שדרוש לתפקידה.</p>
      <div className="table-responsive">
        <table className="table">
          <thead>
            <tr>
              <th scope="col">חברה</th>
              <th scope="col">לשם מה</th>
              <th scope="col">מה היא מקבלת</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>Cloudflare</td>
              <td>הצגת האתר והגנה עליו</td>
              <td>כל התעבורה לאתר, כולל כתובות IP</td>
            </tr>
            <tr>
              <td>Render</td>
              <td>הפעלת השרת שלנו</td>
              <td>כל מה שאתם שולחים לאתר</td>
            </tr>
            <tr>
              <td>Neon</td>
              <td>מסד הנתונים שלנו</td>
              <td>חשבונות, דוגמיות והתקדמות</td>
            </tr>
            <tr>
              <td>Resend</td>
              <td>שליחת דוא"ל</td>
              <td>כתובת הדוא"ל שלכם ותוכן ההודעה</td>
            </tr>
            <tr>
              <td>Groq</td>
              <td>קריאת תמונות ותרגום</td>
              <td>התמונות או טקסט הדוגמית</td>
            </tr>
            <tr>
              <td>Google (Gemini)</td>
              <td>אותו הדבר, כש-Groq לא מצליחה. לא בכל המדינות (ראו 5.2)</td>
              <td>התמונות או טקסט הדוגמית</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p>
        5.1. <strong>שירותי בינה מלאכותית.</strong> התוכן נשלח אליהם כשאתם מבקשים לקרוא תמונות או
        לתרגם דוגמית. אם עורכים דוגמית שכבר יש לה תרגום, גם השורות שהשתנו נשלחות. איננו מצרפים את
        שמכם או את כתובת הדוא"ל שלכם. אנא אל תעלו תמונות שמופיעים בהן אנשים או פרטים אישיים.
      </p>
      <p>
        5.2. <strong>השירות שבו נשתמש תלוי במקום שבו אתם נמצאים:</strong>
      </p>
      <ul>
        <li>
          <strong>
            האזור הכלכלי האירופי (האיחוד האירופי, איסלנד, ליכטנשטיין ונורווגיה), בריטניה ושווייץ:
          </strong>{" "}
          רק Groq. כך גם אם איננו יודעים באיזו מדינה אתם נמצאים.
        </li>
        <li>
          <strong>בכל מקום אחר, כולל ישראל:</strong> קודם Groq. אם Groq לא מצליחה, התוכן נשלח
          ל-Google (Gemini).
        </li>
      </ul>
      <ul>
        <li>
          <strong>Groq</strong> עשויה לשמור את התוכן עד 30 יום כדי לבדוק תקלות או שימוש לרעה.
        </li>
        <li>
          <strong>Google</strong> עשויה להשתמש בתוכן כדי לשפר את מוצריה, ואנשים מטעמה עשויים לקרוא
          אותו. כך פועלת התוכנית החינמית שלה, שבה אנחנו משתמשים.
        </li>
      </ul>
      <p>
        5.3. Cloudflare מעריכה את המדינה שלכם לפי כתובת ה-IP בכל בקשה. איננו שומרים אותה. ההערכה
        עלולה להיות שגויה, למשל אם אתם משתמשים ב-VPN. מה שקובע הוא המקום של מי ששולח את הבקשה. לכן,
        אם שיתפתם או פרסמתם דוגמית ומישהו במדינה אחרת מתרגם אותה, הטקסט שלה עשוי להישלח ל-Google.
      </p>
      <p>
        5.4. <strong>תמונות מאתרים אחרים.</strong> דוגמית שנשמרה מקישור עשויה להציג תמונה שנטענת
        מהאתר המקורי. במקרה כזה האתר ההוא מקבל את כתובת ה-IP שלכם, כאילו ביקרתם בו.
      </p>
      <p>
        5.5. <strong>קישורים.</strong> לאתרים אחרים שאנחנו מקשרים אליהם, כמו Buy Me a Coffee
        ו-Stitch Fiddle, יש מדיניות פרטיות משלהם.
      </p>
      <p>
        5.6. אנחנו עשויים למסור מידע גם כשהחוק דורש זאת, או כדי להגן על זכויותינו או על בטיחותו של
        אדם. לעולם לא נמכור אותו.
      </p>
      <p>
        5.7. <strong>כניסה עם Google, Apple או Microsoft.</strong> אם בחרתם בכך, אתם נכנסים בעמוד של
        החברה עצמה. היא יודעת שאתם משתמשים ב-Yarnboard ומתי נכנסתם, ומקבלת מידע טכני כמו כתובת ה-IP
        שלכם. מדיניות הפרטיות שלה חלה על כך. איננו שולחים לה את הדוגמיות או את הפעילות שלכם באתר.
      </p>

      <h2 className="h4 mt-4">6. היכן המידע נשמר</h2>
      <p>
        החברות האלה עשויות לשמור מידע מחוץ למדינה שלכם, כולל בארצות הברית ובאיחוד האירופי. חוקי
        הפרטיות שם עשויים להיות שונים. אנחנו מסתמכים על תנאי הגנת המידע של החברות כדי לשמור עליו.
      </p>

      <h2 className="h4 mt-4">7. עוגיות ואחסון בדפדפן</h2>
      <p>אנחנו משתמשים רק במה שדרוש לפעולת האתר. אין עוגיות פרסום או ניתוח.</p>
      <ul>
        <li>
          <strong>עוגיית התחברות:</strong> שומרת אתכם מחוברים. היא נמחקת בסגירת הדפדפן. עם "זכרו
          אותי" היא נשמרת 30 יום, ומתחדשת כל עוד משתמשים באתר, עד 180 יום.
        </li>
        <li>
          <strong>עוגיות כניסה:</strong> משמשות רק כשנכנסים עם Google, Apple או Microsoft. אחת נשמרת
          עד 15 דקות, כל עוד אתם בעמוד של החברה. השנייה נשמרת עד 30 דקות, ומכילה את כתובת הדוא"ל,
          השם ומזהה החשבון עד שתסיימו להירשם.
        </li>
        <li>
          <strong>עוגיות אבטחה של Cloudflare:</strong> Cloudflare עשויה להציב אותן כדי להבחין בין
          אנשים לבוטים.
        </li>
        <li>
          <strong>אחסון בדפדפן שלכם:</strong> השפה, הזום בתרשימים, מוני השורות, חומרים שסימנתם, האם
          הייתם מחוברים, ואם אתם משתמשים באתר בלי חשבון, גם ההתקדמות שלכם. המידע נשאר במכשיר שלכם,
          אלא שהתקדמות בשלבי דוגמית עוברת לחשבון אם אתם נרשמים. אפשר למחוק אותו בהגדרות הדפדפן.
        </li>
      </ul>

      <h2 className="h4 mt-4">8. כמה זמן המידע נשמר</h2>
      <ul>
        <li>
          <strong>חשבון, דוגמיות, התקדמות והתראות:</strong> כל עוד החשבון קיים. אפשר למחוק דוגמית
          בעצמכם בכל עת.
        </li>
        <li>
          <strong>אחרי שביקשתם למחוק את החשבון:</strong> נמחק אותו, עם הדוגמיות וההתקדמות, בתוך 30
          יום. עותק עשוי להישאר בגיבויים עד 30 יום נוספים.
        </li>
        <li>
          <strong>יומני שרת:</strong> עד 30 יום.
        </li>
        <li>
          <strong>דוא"ל:</strong> הודעות ששלחתם לנו נשמרות כל עוד הן דרושות לטיפול בפנייה.
        </li>
      </ul>
      <p>ייתכן שנשמור מידע מסוים זמן רב יותר אם החוק מחייב זאת.</p>

      <h2 className="h4 mt-4">9. הזכויות שלכם</h2>
      <p>אפשר לבקש מאיתנו:</p>
      <ul>
        <li>לעיין במידע שיש לנו עליכם או לקבל עותק שלו;</li>
        <li>לתקן מידע שגוי;</li>
        <li>למחוק את החשבון ואת המידע שלכם;</li>
        <li>להגביל או להפסיק שימוש במידע שאתם מתנגדים לו;</li>
        <li>לתת לכם את המידע שלכם בפורמט קובץ נפוץ, כדי להעביר אותו לשירות אחר.</li>
      </ul>
      <p>
        כתבו אל <MailLink /> מכתובת הדוא"ל של החשבון. נענה בתוך 30 יום, ללא תשלום. אם החוק מאפשר לנו
        לסרב לבקשה, נסביר למה.
      </p>
      <p>
        אפשר גם להתלונן לרשות להגנת הפרטיות בישראל, ולתושבי האיחוד האירופי או בריטניה, לרשות הגנת
        המידע המקומית.
      </p>

      <h2 className="h4 mt-4">10. אבטחה</h2>
      <p>
        החיבור לאתר מוצפן, הסיסמאות נשמרות כגיבוב, והגישה למסד הנתונים מוגבלת. אין אתר מאובטח
        לחלוטין. אם אירוע חמור יפגע במידע שלכם, נודיע לכם ולרשויות כנדרש בחוק.
      </p>

      <h2 className="h4 mt-4">11. גיל</h2>
      <p>
        האתר מיועד לבני 18 ומעלה. הורה או אפוטרופוס רשאי לפתוח חשבון עבור ילדו, כמפורט בתקנון
        השימוש. אם נראה לכם שילד מסר לנו מידע ללא רשות, כתבו לנו ונמחק אותו.
      </p>

      <h2 className="h4 mt-4">12. שינויים במדיניות</h2>
      <p>
        אנחנו עשויים לעדכן מדיניות זו. שינוי מהותי יפורסם באתר או יישלח בדוא"ל לפחות 14 ימים לפני
        כניסתו לתוקף.
      </p>
    </>
  );
}

export default function PrivacyPage() {
  const { i18n } = useTranslation();
  const rtl = isRtl(i18n.language);

  return (
    <div dir={rtl ? "rtl" : "ltr"} style={{ maxWidth: "70ch" }}>
      {rtl ? <PrivacyHebrew /> : <PrivacyEnglish />}
    </div>
  );
}
