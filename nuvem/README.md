# Imprimir pelo celular, com o PC desligado

Uma sessão do Claude na nuvem fatia e põe o pedido na fila; o Raspberry busca, manda a foto da mesa e só imprime
depois da confirmação da pessoa.

```
nuvem (fatiar.py) -> fila.py enviar -> API /jobs + S3 privado -> print_queue.py no Raspberry
   -> luz acesa, foto da mesa -> pessoa confirma -> tomada ligada (HA) -> OctoPrint imprime
   -> sincronizar_pasta.py baixa modelo e gcode para Documents\3D quando o PC liga
```

## Regras do Vitor

- **Nada imprime sem o ok dele**, dado depois de ver a foto da mesa e de pôr o filamento. O pedido original não vale como ok.
- **O filamento costuma ficar fora da impressora**, e não há sensor. Todo pedido de ok diz o material, a cor e as gramas,
  e pergunta se o filamento está no lugar e se a mesa está vazia.
- Colocar o filamento e tirar a peça são os únicos passos manuais. O notebook fica desligado: nada pode depender dele.
- Responda em português.

## Passo a passo (para o Claude)

1. `bash nuvem/setup.sh` (uma vez por sessão, ~310 MB).
2. `python3 nuvem/fatiar.py peca.stl --material PLA -o Nome_PLA.gcode`. O nome do gcode leva o material (o site lê dali).
   Só há perfil para PLA e PETG: não invente temperatura. Não sabe o material ou a cor? Pergunte.
3. `python3 nuvem/fila.py enviar Nome_PLA.gcode peca.stl --titulo "..." --material PLA --cor branco --pasta GADGETS/Nome`.
4. Em até ~1 min: `fila.py foto <id> mesa.jpg`. A luz acende e apaga sozinha. **Mostre a foto** com material, cor, gramas e
   tempo, e ofereça: imprimir (filamento já no lugar e mesa vazia), aquecer para carregar o filamento, ou cancelar.
   Se houver algo na mesa ou a foto estiver escura demais, diga.
5. Se ele pedir para carregar: `fila.py aquecer <id>`. Liga a impressora e aquece o bico. Quando `ver` mostrar `heated`
   (uns 3 a 5 min), avise que ele tem 15 min e que o bico está quente. Sem confirmação, o bico desliga sozinho e o pedido
   volta para uma foto nova.
6. Só com o ok dele para **essa** foto: `fila.py confirmar <id> <bedKey>`. A foto vale 30 min e o ok, 10 min. Se passar,
   `fila.py nova-foto <id>` e pergunte de novo.
7. `fila.py ver <id>`: `started` = começou; `failed` traz o motivo em `error`.

Durante a impressão, o Home Assistant manda o andamento para o iPhone dele e, no fim, desliga a tomada depois de esfriar.

Modelos já impressos estão no site: `GET https://api.3d.vsoller.com.br/prints` traz `stlKey`, servido em
`https://3d.vsoller.com.br/<stlKey>`.

Chave: na nuvem, segredo de rede do host `api.3d.vsoller.com.br`, cabeçalho `x-api-key`. Nunca no repositório (é público).

Testes: `python backend/tests/test_jobs.py` e `python scripts/test_fila.py` (não tocam na AWS nem na impressora).
