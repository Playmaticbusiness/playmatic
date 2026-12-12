import type { Metadata } from "next";
import { Inter, Orbitron } from "next/font/google";
import "./globals.css";

const inter = Inter({
  subsets: ["latin"],
  weight: ["300", "400", "500", "600", "700", "800"],
  variable: "--font-inter",
  display: "swap",
});

const orbitron = Orbitron({
  subsets: ["latin"],
  weight: ["700", "800"],
  variable: "--font-orbitron",
  display: "swap",
});

export const metadata: Metadata = {
  title: {
    default: "PLAYMATIC | Panel de Reservas y Automatización IA en Instagram",
    template: "%s | PLAYMATIC",
  },
  description:
    "Software de administración Playmatic para restaurantes: gestión determinista de reservas, captura de parámetros del bot en Instagram Direct y WhatsApp Cloud API.",
  icons: {
    icon: [
      { url: "/favicon.svg", type: "image/svg+xml" },
      { url: "/playmatic-icon.png", type: "image/png" },
    ],
    shortcut: "/favicon.svg",
    apple: "/playmatic-icon.png",
  },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="es" className={`${inter.variable} ${orbitron.variable} dark`}>
      <body className="min-h-screen bg-[#121316] font-sans text-white antialiased selection:bg-[#00f2fe]/25 selection:text-[#00f2fe]">
        {children}
      </body>
    </html>
  );
}
