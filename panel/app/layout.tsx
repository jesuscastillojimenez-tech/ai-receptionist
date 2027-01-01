import type { Metadata } from "next";
import "./globals.css";

// Sin fuentes de Google: `next/font/google` las descarga al compilar y el panel debe compilar sin internet.
export const metadata: Metadata = {
  title: "Recepcionista",
  description: "Panel de la recepcionista de IA de la veterinaria: urgencias, citas y pláticas de WhatsApp y llamadas",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="es" className="h-full antialiased">
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}
