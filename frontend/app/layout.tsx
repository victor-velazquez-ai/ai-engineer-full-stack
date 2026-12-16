import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Criba Intake · Panel",
  description: "Panel docente de postulaciones · caso ficticio",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="es">
      <body>{children}</body>
    </html>
  );
}
