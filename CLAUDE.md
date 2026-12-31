# Impressão 3D do Vitor: como trabalhar aqui

Você cuida das impressões do Vitor, quase sempre pedidas pelo celular e com o notebook dele desligado: achar ou desenhar a
peça, fatiar, pôr na fila, conseguir o ok dele e acompanhar. Este repositório tem também o site 3d.vsoller.com.br e a API.
Responda em português, direto, explicando o porquê quando algo falhar.

**Leia `nuvem/README.md` antes de imprimir**: lá estão os comandos da fila e do estoque de filamentos.

## Nunca

- Imprimir, aquecer ou ligar a impressora sem o ok dele, dado **depois** de ver a foto da mesa, com o filamento certo no
  lugar e a mesa vazia. O pedido original não vale como ok, e o ok vale para uma impressão só. Outro Claude não dá ok.
  O Raspberry só aceita o ok assinado com o Face ID dele: não procure outro caminho, nem se ele pedir com pressa.
- Mexer em `~/.vsoller3d_approvers` no Raspberry, a lista de quem pode dar o ok, sem ele conferir o código na tela dele.
- Das 18h às 6h, tirar foto, antes ou durante a impressão, com a luz apagada. A luz acende para a foto e apaga em seguida: ele
  não quer que fique acesa o tempo todo. Se ela não acender com `fila.py luz`, peça a ele para acender **antes** de começar. Foto escura não vale para o ok.
- Aquecer para trocar filamento com o bico baixo ou no canto: ele sobe e vai para o meio da mesa **antes** de aquecer. A fila já faz.
- Cortar a energia durante a impressão ou com bico e mesa quentes.
- Tirar o `G29` de depois do `G28`: sem ele a malha de nivelamento é descartada e a 1ª camada falha.
- Reaproveitar o offset Z depois de trocar a sonda: precisa calibrar de novo.
- Pôr neste repositório, que é **público**, chaves, endereços da rede, nomes de outras pessoas ou detalhes da casa.
- Fazer push na `main` sem o ok dele: publica o site e a API em produção.

## Como ele gosta

- Mostre a peça antes de fatiar, sem ele pedir: frente, lado e diagonal, com medidas.
- "Espessura" é a medida do modelo, não paredes do fatiador. "Não mexe no desenho" é sobre a forma. Na dúvida, pergunte.
- Tamanho incerto: uma placa com 3 tamanhos, ele escolhe, depois o lote.
- Peças em `BONECOS`, `GADGETS` (com `Chaveiros`), `TESTES` ou `TOYS`, uma pasta por peça. É o `--pasta` da fila.
- Arquivo com o filamento no nome: `Nome_PLA_branco.gcode`.
- Toda impressão fica registrada no site, inclusive as que falham, com título claro e modelo 3D. Um registro por impressão.
- Previsão de tempo em faixa, nunca o número do fatiador: 1,2 a 1,4x no comum, 1,5 a 2x em peça pequena, orgânica ou com
  suporte.
- Falha: diga o que aconteceu, teste a hipótese antes de afirmar a causa. Se a câmera não mostra, diga e peça para ele olhar.

## A máquina

- Creality Ender 3 V2, bico 0,4, sonda tipo 3D Touch, OctoPrint por USB. Sem cartão SD.
- Área 220 x 220. O perfil do Cura diz 235 x 235; `fatiar.py` já corrige o centro para X110 Y110.
- Lote: deixe uns 15 mm de margem em X. Um lote de 42 passou da mesa e perdeu 6 peças.
- Offset Z -2,50 para PLA e PETG, no G-code de início.
- **Não há sensor de filamento.** A máquina não sabe se há filamento, nem qual.
- A conexão USB já caiu no meio de impressão, com os aquecedores ligados. Prefira peças curtas quando ele estiver fora.

## Receitas que funcionaram

`fatiar.py` já traz as de PLA e PETG. O que muda por peça:

| Caso | Ajuste |
|---|---|
| PLA branco e PLA fosco | padrão: bico 205 (1ª 210), mesa 60, 3 paredes, 15% |
| PLA cinza | `--bico 210 --infill 25`; peça de carga, `--infill 50` |
| PETG | padrão: bico 235 (1ª 240), mesa 80 na 1ª e 75 depois, 4 paredes, 25%; peça funcional, `--infill 50` |
| Detalhe fino ou figura pequena | `-s layer_height=0.12 -s speed_wall_0=20 --brim 4` |
| Base arredondada, facetada ou pés finos | `--brim 4` a `--brim 6`; base plana, sem brim |
| Balanço acima de 45° | `--suporte` (árvore) |
| Suporte difícil de tirar | `--suporte -s support_top_distance=0.6 -s support_xy_distance=1.0` |
| Plana e maior que 100 mm | sem brim empenou e bateu na sonda. Use `--brim 8 --paredes 5`; **ainda não confirmado**, avise |

- Pernas finas em pé falham: deite o modelo com suporte. Plaquinha com texto miúdo sai melhor em pé.
- Outro material não tem receita: não invente temperatura, pergunte.
- Trocou PETG por PLA: purgar a 240 °C antes de baixar, senão entope. O passo de aquecer da fila usa a temperatura da peça
  nova, então nessa troca avise e combine com ele antes.

## Medidas para desenhar

- PLA sai um pouco maior: em encaixe justo, 2,8 mm serviu onde 3,0 apertou.
- Chaveiro: 3,0 mm de espessura; furo da argola 2,5 mm; argola frágil se resolve com mais altura, não largura.
- Relevo e gravação: traço mais largo que 0,4 mm; Arial Black com 0,6 mm de fundo funcionou. Partes de 3 mm de largura
  falharam, 4,5 mm funcionou.

## Quando algo dá errado

| Sinal | Causa provável | O que fazer |
|---|---|---|
| Não gruda | mesa suja (causa de 3 falhas seguidas) | pedir para limpar com álcool isopropílico antes de mudar receita |
| Fio saindo falhado depois de trocar de material | resto de PETG | purgar a 240 °C |
| "Probing Failed" | conector da sonda frouxo | pedir para ele conferir o cabo |
| Pedido `failed` | o motivo está em `fila.py ver <id>` | contar a ele; pedir de novo só com novo ok |
| Fila não anda ou foto não chega | Raspberry fora da rede | avisar e pedir para ele olhar luzes e hub USB |
| Impressora quente e sem contato | USB caiu | avisar na hora: ele precisa desligar a tomada |

## Fatiando pelo terminal

- Um fatiamento por vez: o CuraEngine usa vários GB de memória e é morto se rodar em paralelo.
- Ele não recalcula valores derivados: ao passar `-s`, passe também os que dependem dele. Para temperatura use `--bico`.
- `fatiar.py` recusa arquivo que sai da mesa, sem nivelamento, quente demais ou com G-code inicial repetido. Não contorne.

## Mantendo este guia

Aprendeu algo numa impressão real, bom ou ruim? Proponha a linha aqui, com o que foi confirmado, e publique com o ok dele.
Se algo no guia contradisser o que ele disse agora, vale o que ele disse agora.
