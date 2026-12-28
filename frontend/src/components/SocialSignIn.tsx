import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { fetchSignInProviders, signInUrl, type SignInProvider } from "../api/client";
import { AppleLogo, GoogleLogo, MicrosoftLogo } from "./ProviderLogos";

/** Brand names, the same in both languages. */
export const PROVIDER_NAMES: Record<SignInProvider, string> = {
  google: "Google",
  apple: "Apple",
  microsoft: "Microsoft",
};

const LOGOS = { google: GoogleLogo, apple: AppleLogo, microsoft: MicrosoftLogo };

export function ProviderButtons({ providers, remember = false }: { providers: SignInProvider[]; remember?: boolean }) {
  const { t, i18n } = useTranslation();
  return (
    <div className="d-grid gap-2">
      {providers.map((provider) => {
        const Logo = LOGOS[provider];
        return (
          // A plain link: the server redirects it to the provider.
          <a
            key={provider}
            href={signInUrl(provider, i18n.language === "he" ? "he" : "en", remember)}
            className={`btn provider-button provider-button-${provider}`}
          >
            <Logo />
            {t("auth.social.continueWith", { provider: PROVIDER_NAMES[provider] })}
          </a>
        );
      })}
    </div>
  );
}

/**
 * "or", then a button for each account the site accepts. Nothing at all
 * until the server says which are set up, or if none are.
 */
export default function SocialSignIn({ remember = false }: { remember?: boolean }) {
  const { t } = useTranslation();
  const [providers, setProviders] = useState<SignInProvider[]>([]);

  useEffect(() => {
    let current = true;
    fetchSignInProviders().then(
      (answer) => {
        if (current) setProviders(answer.providers);
      },
      // The email form still works without them.
      () => {},
    );
    return () => {
      current = false;
    };
  }, []);

  if (providers.length === 0) return null;
  return (
    <>
      <div className="d-flex align-items-center gap-2 my-3 small text-muted">
        <hr className="flex-grow-1 my-0" />
        {t("auth.social.or")}
        <hr className="flex-grow-1 my-0" />
      </div>
      <ProviderButtons providers={providers} remember={remember} />
    </>
  );
}
