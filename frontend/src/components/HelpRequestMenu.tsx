import { useState } from 'react';
import { Alert } from 'react-native';
import { api, errorMessage, HelpRequest, Role } from '../api';
import { ConfirmDialog } from './Feedback';
import { ActionSheet, EditTextSheet, MenuAction } from './Menu';
import { toast } from './Toast';

/**
 * 도움 요청 더보기 메뉴 (목록 카드 · 상세 화면 공용)
 * - 수행자: 목록에서 삭제 (이 휴대폰의 내 목록에서만 숨김. AI 서버에는 질문 수정·요청 취소가 없다)
 * - 전수자: 답변한 요청만 → 답변 수정 · 목록에서 삭제 (답하지 않은 요청은 지울 수 없음)
 */
export function useHelpRequestMenu({
  role,
  onChanged,
  onDeleted,
}: {
  role: Role;
  onChanged: (h: HelpRequest) => void;
  onDeleted: (id: string) => void;
}) {
  const [menuFor, setMenuFor] = useState<HelpRequest | null>(null);
  const [editFor, setEditFor] = useState<HelpRequest | null>(null);
  const [deleteFor, setDeleteFor] = useState<HelpRequest | null>(null);

  const answered = (h: HelpRequest) => h.status === 'ANSWERED';
  const canOpen = (h: HelpRequest) => role === 'PERFORMER' || answered(h);

  const actions = (h: HelpRequest): MenuAction[] => {
    if (role === 'EXPERT') {
      return [
        { label: '답변 수정', icon: 'edit-2', onPress: () => setEditFor(h) },
        { label: '목록에서 삭제', icon: 'trash-2', destructive: true, onPress: () => setDeleteFor(h) },
      ];
    }
    return [{ label: '목록에서 삭제', icon: 'trash-2', destructive: true, onPress: () => setDeleteFor(h) }];
  };

  const remove = async () => {
    const h = deleteFor;
    setDeleteFor(null);
    if (!h) return;
    try {
      await api.hideHelpRequest(role, h.id);
      onDeleted(h.id);
      toast.show('목록에서 삭제했어요.');
    } catch (e) {
      Alert.alert('삭제하지 못했어요', errorMessage(e));
    }
  };

  const confirm =
    role === 'PERFORMER' && deleteFor && !answered(deleteFor)
      ? {
          title: '이 요청을 목록에서 삭제할까요?',
          description: '내 목록에서만 사라져요. 전수자에게 보낸 질문은 취소되지 않아요.',
          confirmLabel: '삭제',
          cancelLabel: '취소',
        }
      : {
          title: '이 요청을 목록에서 삭제할까요?',
          description:
            role === 'PERFORMER'
              ? '내 목록에서만 사라져요. 삭제하면 이 답변을 다시 볼 수 없어요.'
              : '받은 요청 목록에서만 사라져요. 업무 수행자는 답변을 계속 볼 수 있어요.',
          confirmLabel: '삭제',
          cancelLabel: '취소',
        };

  const elements = (
    <>
      <ActionSheet
        visible={!!menuFor}
        title={menuFor?.question}
        actions={menuFor ? actions(menuFor) : []}
        onClose={() => setMenuFor(null)}
      />
      <EditTextSheet
        visible={!!editFor}
        title="답변 수정"
        description="고친 답변은 업무 수행자의 요청 상세에 바로 반영되고, 다음 질문부터 AI가 이 답을 근거로 써요."
        label="답변"
        initial={editFor?.answer ?? ''}
        multiline
        onSave={async (value) => {
          if (!editFor) return;
          onChanged(await api.answerHelpRequest(editFor, value));
          toast.show('답변을 수정했어요.');
        }}
        onClose={() => setEditFor(null)}
      />
      <ConfirmDialog
        visible={!!deleteFor}
        title={confirm.title}
        description={confirm.description}
        confirmLabel={confirm.confirmLabel}
        cancelLabel={confirm.cancelLabel}
        destructive
        onCancel={() => setDeleteFor(null)}
        onConfirm={remove}
      />
    </>
  );

  return { open: setMenuFor, edit: setEditFor, remove: setDeleteFor, canOpen, elements };
}
