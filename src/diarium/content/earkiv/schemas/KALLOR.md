# Källor för scheman i E-ARK-paketet

Filerna följer med i varje paket (mappen schemas/), så som E-ARK CSIP och Riksarkivets exempel gör.
Hämtade 2026-09-27. Ändra dem inte: kontrollsummorna ska stämma med originalen.

| Fil | Källa |
|---|---|
| mets.xsd | METS 1.12, från github.com/DILCISBoard/E-ARK-CSIP, tagg v2.1.0, schema/mets.xsd (samma fil som i Riksarkivets IP_example_1) |
| DILCISExtensionMETS.xsd | E-ARK CSIP v2.1.0, schema/DILCISExtensionMETS.xsd |
| DILCISExtensionSIPMETS.xsd | E-ARK SIP v2.1.0, schema/DILCISExtensionSIPMETS.xsd |
| ERMS.xsd, erms.sch | CITS ERMS v2.1.2 (github.com/DILCISBoard/CITS-ERMS, tagg v2.1.2) = FGS Ärendehantering 2.0 |
| premis-v3-0.xsd | PREMIS 3.0, från Riksarkivets IP_example_1 (xml.ra.se/e-arkiv/implementation-IP/version10/IP_example_1.zip) |
| SNAadditionalPackageInfo.xsd | Riksarkivet, xml.ra.se/e-arkiv/implementation-IP/version10/SNAadditionalPackageInfo.xsd |
| xlink.xsd | Library of Congress xlink.xsd (den som mets.xsd importerar), kopia från github.com/keeps/commons-ip, src/main/resources/schemas2/xlink.xsd |

FGS Paketstruktur 2.0 = E-ARK CSIP 2.1.0 + E-ARK SIP 2.1.0. FGS Ärendehantering 2.0 = CITS ERMS 2.1.2 (xml.ra.se/e-arkiv/, gällande från 2023-03-30).
