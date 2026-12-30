"""Pārbauda, vai app/refs.py pareizi saprot runā nosauktas rakstuvietas (85 piemēri).

    python parbaudi_rakstuvietas.py <mape app>

Vajag tikai rapidfuzz; modeļi un Bībeles teksti nav vajadzīgi. Izejas kods 1, ja ir jauna kļūda.
Pantu skaits šeit netiek pārbaudīts (tikai nodaļu); īstie panti ir programmas Bībeles failos.
Katru reālā svētrunā atrastu kļūdu pievieno sarakstam T: (teiktais, (grāmata, nodaļa, pants, līdz) vai None).
"""
import sys
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else "app")
sys.stdout.reconfigure(encoding="utf-8")
from refs import find_refs

CH=[50,40,27,36,34,24,21,4,31,24,22,25,29,36,10,13,10,42,150,31,12,8,66,52,5,48,12,14,3,9,1,4,7,3,3,3,2,14,3,28,16,24,21,28,16,16,13,6,6,4,4,5,3,6,4,3,1,13,5,5,3,5,1,1,1,22]
class B:
    def valid(s,b,c,v=None): return 1<=b<=66 and 1<=c<=CH[b-1] and (v is None or 1<=v<=(176 if (b,c)==(19,119) else 89))
T=[("Jāņa evaņģēlija trešā nodaļa sešpadsmitais pants",(43,3,16,None)),("Jāņa evaņģēlijā 3. nodaļā 16. pantā",(43,3,16,None)),("Jāņa 3:16",(43,3,16,None)),
("Mateja evaņģēlijs piektā nodaļa no trešā līdz divpadsmitajam pantam",(40,5,3,12)),("pirmajā vēstulē korintiešiem trīspadsmitajā nodaļā ceturtajā pantā",(46,13,4,None)),
("Pāvila otrā vēstule Timotejam trešā nodaļa sešpadsmitais pants",(55,3,16,None)),("1. Korintiešiem 13:4-7",(46,13,4,7)),("divdesmit trešais psalms",(19,23,None,None)),
("simt deviņpadsmitais psalms simt piektais pants",(19,119,105,None)),("119. psalms 105. pants",(19,119,105,None)),("Psalms 23:1",(19,23,1,None)),
("Romiešiem astotā nodaļa divdesmit astotais pants",(45,8,28,None)),("vēstulē romiešiem 8. nodaļa 28. pants",(45,8,28,None)),("Jāņa atklāsmes grāmata trešā nodaļa divdesmitais pants",(66,3,20,None)),
("Atklāsmes 3:20",(66,3,20,None)),("Apustuļu darbi otrā nodaļa trīsdesmit astotais pants",(44,2,38,None)),("Jesajas grāmata piecdesmit trešā nodaļa piektais pants",(23,53,5,None)),
("pirmā Mozus grāmata pirmā nodaļa pirmais pants",(1,1,1,None)),("1. Mozus 1:1",(1,1,1,None)),("Mozus pirmā grāmata, divpadsmitā nodaļa, otrais pants",(1,12,2,None)),
("Jāņa pirmā vēstule ceturtā nodaļa astotais pants",(62,4,8,None)),("Pirmajā Jāņa vēstulē ceturtajā nodaļā astotajā pantā",(62,4,8,None)),("Ebrejiem vienpadsmitā nodaļa pirmais pants",(58,11,1,None)),
("Jēkaba vēstule pirmā nodaļa piektais un sestais pants",(59,1,5,None)),("Filipiešiem 4:13",(50,4,13,None)),("Efeziešiem otrā nodaļa astotais, devītais pants",(49,2,8,None)),
("Sakāmvārdi trešā nodaļa piektais pants",(20,3,5,None)),("Salamana pamācības trešajā nodaļā piektajā pantā",(20,3,5,None)),("Jeremijas 29. nodaļa 11. pants",(24,29,11,None)),
("Lūkas evaņģēlijs piecpadsmitā nodaļa vienpadsmitais pants",(42,15,11,None)),("Marka evaņģēlija 16. nodaļas 15. pants",(41,16,15,None)),("Jūdas vēstule trešais pants",(65,1,3,None)),
("Galatiešiem piektā nodaļa divdesmit otrais un divdesmit trešais pants",(48,5,22,None)),("Otrā Samuēla grāmata septītā nodaļa",(10,7,None,None)),("Zaharijas ceturtā nodaļa sestais pants",(38,4,6,None)),
("Marka divi bērni ir skolā",None),("Jānim trīs reizes teica",None),("mums ir trīs draugi un pieci suņi",None),("Pēteris un Jānis gāja uz templi",None),("Tits aizgāja uz veikalu ar diviem bērniem",None),
("Ozejas grāmata sestā nodaļa sestais pants",(28,6,6,None)),("Pētera pirmā vēstule piektā nodaļa septītais pants",(60,5,7,None)),("Kolosiešiem trešā nodaļa divdesmit trešais pants",(51,3,23,None)),
("Mācītājs Salamans trešā nodaļa pirmais pants",(21,3,1,None)),("Raudu dziesmas trešā nodaļa divdesmit otrais pants",(25,3,22,None)),("Jozuas pirmā nodaļa devītais pants",(6,1,9,None)),("Nehemijas astotā nodaļa desmitais pants",(16,8,10,None)),
("Daniēla trešā nodaļa septiņpadsmitais pants",(27,3,17,None)),("Joēla otrā nodaļa divdesmit astotais pants",(29,2,28,None)),("Īsajā Tita vēstulē otrā nodaļa vienpadsmitais pants",(56,2,11,None)),("Vēstule Titam otrā nodaļa vienpadsmitais pants",(56,2,11,None))]
T+=[("Salamans Mācītājs trešā nodaļa pirmais pants",(21,3,1,None)),("Mācītāja grāmata trešā nodaļa pirmais pants",(21,3,1,None)),("Salamana mācītāja trešā nodaļa pirmais pants",(21,3,1,None)),
("Atveram Jāņa evaņģēliju, piecpadsmito nodaļu, piekto pantu",(43,15,5,None)),("lasīsim no Lūkas evaņģēlija otrās nodaļas, sākot no pirmā panta",(42,2,1,None)),("Mateja sestajā nodaļā trīsdesmit trešajā",(40,6,33,None)),
("Mateja evaņģēlijs divdesmit astotā nodaļa deviņpadsmitais līdz divdesmitais pants",(40,28,19,20)),("Romiešiem desmitajā nodaļā no devītā panta līdz trīspadsmitajam",(45,10,9,13)),
("Pirmā Tesaloniķiešiem piektā nodaļa septiņpadsmitais pants",(52,5,17,None)),("Augstā dziesma otrā nodaļa ceturtais pants",(22,2,4,None)),("Ecēhiēla trīsdesmit sestā nodaļa divdesmit sestais pants",(26,36,26,None)),
("Mihas sestā nodaļa astotais pants",(33,6,8,None)),("Habakuka otrā nodaļa ceturtais pants",(35,2,4,None)),("Maleahija trešā nodaļa desmitais pants",(39,3,10,None)),("Soģu grāmatas sestā nodaļa divpadsmitais pants",(7,6,12,None)),
("Rutes grāmata pirmā nodaļa sešpadsmitais pants",(8,1,16,None)),("Esteres ceturtā nodaļa četrpadsmitais pants",(17,4,14,None)),("Ījaba grāmata pirmā nodaļa divdesmit pirmais pants",(18,1,21,None)),("otrā Laiku grāmata septītā nodaļa četrpadsmitais pants",(14,7,14,None)),
("Deviņdesmit pirmais psalms, pirmais pants",(19,91,1,None)),("simtais psalms",(19,100,None,None)),("simts divdesmit pirmais psalms pirmais un otrais pants",(19,121,1,None)),("Dāvida psalms divdesmit trīs",(19,23,None,None)),
("Jānis mums raksta savā pirmajā vēstulē piektajā nodaļā četrpadsmitajā pantā",(62,5,14,None)),("Apustulis Pāvils vēstulē filipiešiem saka ceturtajā nodaļā sestajā pantā",(50,4,6,None)),("Otrajā Korintiešu vēstulē piektajā nodaļā septiņpadsmitajā pantā",(47,5,17,None)),
("Otrais Pētera vēstules pirmā nodaļa trešais pants",(61,1,3,None)),("Trešā Jāņa vēstule otrais pants",(64,1,2,None)),("Pēteris trīs reizes noliedza Jēzu",None),("Daniēls bija lauvu bedrē septiņas stundas",None),("Jonas trīs dienas bija zivī",None),("Marks nopirka piecas grāmatas",None),("Ruta un Estere atnāca pulksten desmitos",None),("Lūka 5 minūtes gaidīja",None)]
# zināmi trūkumi 2026.12.24.1 versijā: kad salabo, izņem no šejienes
ZINAMI={"Mācītājs Salamans trešā nodaļa pirmais pants","Dāvida psalms divdesmit trīs",
"Jānis mums raksta savā pirmajā vēstulē piektajā nodaļā četrpadsmitajā pantā","Lūka 5 minūtes gaidīja"}

ok = bad = 0
for s, e in T:
    r = find_refs([(w, i * .5, i * .5 + .4) for i, w in enumerate(s.split())], B())
    g = [(x["book"], x["ch"], x["v"], x["v2"]) for x in r]
    good = not g if e is None else bool(g) and g[0] == e and r[0]["kind"] != "neskaidra"
    ok += good
    if not good:
        jauna = s not in ZINAMI
        bad += jauna
        print("JAUNA KĻŪDA" if jauna else "zināms", "|", s, "| gaidīts", e, "| ir", [(x, y["kind"]) for x, y in zip(g, r)])
    elif s in ZINAMI:
        print("SALABOTS (izņem no ZINAMI) |", s)
print(f"{ok} no {len(T)} pareizi, jaunas kļūdas: {bad}")
sys.exit(1 if bad else 0)
