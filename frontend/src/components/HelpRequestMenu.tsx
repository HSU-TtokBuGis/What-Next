import { useState } from 'react';
import { Alert } from 'react-native';
import { api, errorMessage, HelpRequest, Role } from '../api';
import { ConfirmDialog } from './Feedback';
import { ActionSheet, EditTextSheet, MenuAction } from './Menu';
import { toast } from './Toast';

/**
 * 도움 요청 더보기 메뉴 (목록 카드 · 상세 화면 공용)
 * - 수행자: 답변 전 → 질문 수정 · 요청 취소 / 답변 후 → 목록에서 삭제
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
    if (!answered(h)) {
      return [
        { label: '질문 수정', icon: 'edit-2', onPress: () => setEditFor(h) },
        { label: '요청 취소', icon: 'x-circle', destructive: true, onPress: () => setDeleteFor(h) },
      ];
    }
    return [{ label: '목록에서 삭제', icon: 'trash-2', destructive: true, onPress: () => setDeleteFor(h) }];
  };

  const remove = async () => {
    const h = deleteFor;
    setDeleteFor(null);
    if (!h) return;
    try {
      await api.deleteHelpRequest(h.id);
      onDeleted(h.id);
      toast.show(role === 'PERFORMER' && !answered(h) ? '도움 요청을 취소했어요.' : '목록에서 삭제했어요.');
    } catch (e) {
      Alert.alert('삭제하지 못했어요', errorMessage(e));
    }
  };

  const confirm =
    role === 'PERFORMER' && deleteFor && !answered(deleteFor)
      ? {
          title: '도움 요청을 취소할까요?',
          description: '보낸 질문이 사라지고, 전수자도 더 이상 이 요청을 볼 수 없어요.',
          confirmLabel: '요청 취소',
          cancelLabel: '계속 기다리기',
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
        title={role === 'EXPERT' ? '답변 수정' : '질문 수정'}
        description={
          role === 'EXPERT' ? '고친 답변은 업무 수행자의 요청 상세에 바로 반영돼요.' : '전수자가 답변하기 전까지만 고칠 수 있어요.'
        }
        label={role === 'EXPERT' ? '답변' : '질문'}
        initial={(role === 'EXPERT' ? editFor?.answer : editFor?.question) ?? ''}
        multiline
        onSave={async (value) => {
          if (!editFor) return;
          const updated =
            role === 'EXPERT' ? await api.answerHelpRequest(editFor.id, value) : await api.updateHelpRequest(editFor.id, value);
          onChanged(updated);
          toast.show(role === 'EXPERT' ? '답변을 수정했어요.' : '질문을 수정했어요.');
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
