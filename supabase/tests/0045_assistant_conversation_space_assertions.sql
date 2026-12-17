-- Assert existing history defaults to Kati and conversation space cannot be changed.
DO $$
DECLARE
  test_user uuid := '10000000-0000-0000-0000-000000000091';
  kati_id uuid;
  pixel_id uuid;
  assistant_space text;
BEGIN
  INSERT INTO auth.users(id) VALUES (test_user) ON CONFLICT (id) DO NOTHING;
  PERFORM set_config('request.jwt.claim.role','service_role',true);
  INSERT INTO public.assistant_conversations(user_id,title)
  VALUES (test_user,'Legacy Kati conversation')
  RETURNING id INTO kati_id;
  SELECT assistant_id INTO assistant_space
    FROM public.assistant_conversations WHERE id=kati_id;
  IF assistant_space <> 'kati' THEN
    RAISE EXCEPTION 'legacy assistant conversations must default to Kati';
  END IF;

  INSERT INTO public.assistant_conversations(user_id,title,assistant_id)
  VALUES (test_user,'Pixel conversation','pixel')
  RETURNING id INTO pixel_id;
  SELECT assistant_id INTO assistant_space
    FROM public.assistant_conversations WHERE id=pixel_id;
  IF assistant_space <> 'pixel' THEN
    RAISE EXCEPTION 'Pixel conversation space was not persisted';
  END IF;

  BEGIN
    UPDATE public.assistant_conversations SET assistant_id='kati' WHERE id=pixel_id;
    RAISE EXCEPTION 'assistant conversation space unexpectedly changed';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM = 'assistant conversation space unexpectedly changed' THEN
      RAISE;
    END IF;
    IF SQLERRM <> 'assistant_conversation_space_immutable' THEN
      RAISE;
    END IF;
  END;
END;
$$;
