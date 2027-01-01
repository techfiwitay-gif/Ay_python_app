const controls = document.querySelector('.studio-switch');
const phones = document.querySelector('.studio-phones');
const choices = controls.querySelectorAll('button');
controls.hidden = false;
choices.forEach((button, index) => {
  button.addEventListener('click', () => {
    phones.classList.toggle('show-vocalframe', index === 1);
    choices.forEach(choice => choice.setAttribute('aria-pressed', String(choice === button)));
  });
});
